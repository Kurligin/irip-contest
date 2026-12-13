"""Batch runs: a table of runs in the app database polled by the worker process."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.analysis.analyze import Analyzer
from app.config import get_settings
from app.db import SessionLocal
from app.judging import examples
from app.judging.comment import TaskOutcome, draft_comment
from app.judging.grade import pick_counted, primary_groups, task_score
from app.judging.judge import judge_submission
from app.models import (
    Analysis,
    BatchRun,
    Grade,
    GroupSettings,
    Practice,
    Submission,
    sync_schema,
)
from app.sandbox import get_sandbox
from app.sandbox.base import Sandbox

POLL_SECONDS = 10

log = logging.getLogger("app.queue")

Analyze = Callable[[Session, Submission], Awaitable[None]]


def next_run_at(deadline: datetime, run_hour: int, tz: str) -> datetime:
    """The nearest run_hour:00 in tz strictly after the deadline."""
    local = deadline.astimezone(ZoneInfo(tz))
    at = local.replace(hour=run_hour, minute=0, second=0, microsecond=0)
    return at if at > local else at + timedelta(days=1)


def schedule_batch(
    session: Session, practice_id: int, group_id: int, at: datetime | None
) -> BatchRun:
    """None — run now (a manual run already queued or running is returned
    instead of a second one); a time moves the queued night run or adds one."""
    if at is None:
        manual = session.scalars(
            select(BatchRun).where(
                BatchRun.practice_id == practice_id,
                BatchRun.group_id == group_id,
                BatchRun.status.in_(("queued", "running")),
                BatchRun.nightly.is_(False),
            )
        ).first()
        if manual is not None:
            return manual
    else:
        queued = _queued_nightly(session, practice_id, group_id)
        if queued is not None:
            queued.scheduled_at = at
            return queued
    batch = BatchRun(
        practice_id=practice_id,
        group_id=group_id,
        scheduled_at=at or datetime.now(UTC),
        nightly=at is not None,
    )
    session.add(batch)
    session.flush()
    return batch


def _queued_nightly(
    session: Session, practice_id: int, group_id: int
) -> BatchRun | None:
    return session.scalars(
        select(BatchRun)
        .where(
            BatchRun.practice_id == practice_id,
            BatchRun.group_id == group_id,
            BatchRun.status == "queued",
            BatchRun.nightly,
        )
        .order_by(BatchRun.id)
    ).first()


def plan_nightly(session: Session, practice_id: int, group_id: int) -> BatchRun | None:
    """Queue the night run after the group deadline; call on every settings change."""
    gs = session.get(GroupSettings, (practice_id, group_id))
    if gs is None or gs.deadline is None:
        queued = _queued_nightly(session, practice_id, group_id)
        if queued is not None:
            session.delete(queued)
        return None
    settings = get_settings()
    hour = settings.run_hour if gs.run_hour is None else gs.run_hour
    # a deadline already passed: the nearest night, never right now
    at = next_run_at(max(gs.deadline, datetime.now(UTC)), hour, settings.tz)
    return schedule_batch(session, practice_id, group_id, at)


async def process_batch(
    session: Session,
    sandbox: Sandbox,
    batch: BatchRun,
    analyze: Analyze | None = None,
) -> None:
    practice = session.get_one(Practice, batch.practice_id)
    gs = session.get(GroupSettings, (batch.practice_id, batch.group_id))
    deadline = gs.deadline if gs else None
    primary = primary_groups(practice.course_id)
    user_ids = session.scalars(
        select(primary.c.user_id).where(primary.c.group_id == batch.group_id)
    ).all()

    counted: dict[tuple[int, int], Submission] = {}
    to_judge: list[Submission] = []
    for user_id in user_ids:
        for task in practice.live_tasks:
            subs = list(
                session.scalars(
                    select(Submission).where(
                        Submission.user_id == user_id, Submission.task_id == task.id
                    )
                )
            )
            sub, _ = pick_counted(subs, deadline)
            if sub is None:
                continue
            for s in subs:
                s.late = deadline is not None and s.created_at > deadline
            counted[(user_id, task.id)] = sub
            to_judge.append(sub)
            last = max(subs, key=lambda s: (s.created_at, s.id))
            if last is not sub:
                to_judge.append(last)

    scores: dict[int, float] = {}
    limit = asyncio.Semaphore(get_settings().max_parallel)

    async def judge(sub: Submission) -> None:
        try:
            async with limit:
                runs = await judge_submission(session, sandbox, sub)
        except Exception:
            # bad limits or a sandbox failure on one submission must not stop the batch
            log.exception("submission %s failed to run", sub.id)
            sub.status = "error"
            return
        verdicts = [r.verdict for r in runs]
        score = task_score(verdicts, sub.task.max_score, sub.task.scoring)  # type: ignore[arg-type]
        if score is None:
            sub.status = "error"
        else:
            scores[sub.id] = score

    await asyncio.gather(*(judge(sub) for sub in to_judge))
    errors = sum(sub.status == "error" for sub in to_judge)
    if errors:
        batch.error = f"ошибок песочницы: {errors}"
        if errors == len(to_judge):
            batch.status = "failed"

    if analyze is not None:
        # task by task: a work is compared with the others of its task, and their
        # fingerprints stay in the cache
        for sub in sorted(to_judge, key=lambda s: s.task_id):
            await asyncio.sleep(0)  # the examples of new works are checked meanwhile
            sub_id = sub.id  # read before: a failed flush would make this raise
            try:
                # a database error in one analysis rolls back only its savepoint
                with session.begin_nested():
                    await analyze(session, sub)
            except Exception:
                # the analysis is advisory: verdicts and scores still count
                log.exception("analysis of submission %s failed", sub_id)

    for user_id in user_ids:
        grade = session.scalars(
            select(Grade).where(
                Grade.user_id == user_id, Grade.practice_id == practice.id
            )
        ).first()
        if grade is None:
            grade = Grade(user_id=user_id, practice_id=practice.id)
            session.add(grade)
        if grade.locked_in_person:
            continue
        old = grade.task_scores or {}
        task_scores = {}
        for task in practice.live_tasks:
            sub = counted.get((user_id, task.id))
            if sub is None:
                continue
            key = str(task.id)
            if sub.id in scores:
                task_scores[key] = scores[sub.id]
            elif key in old:
                # a sandbox failure must not wipe the score of the last good run
                task_scores[key] = old[key]
        grade.task_scores = task_scores
        grade.prelim_score = (
            round(sum(task_scores.values()), 2) if task_scores else None
        )
        grade.prelim_comment = draft_comment(
            _outcomes(session, practice, counted, user_id)
        )


def _outcomes(
    session: Session,
    practice: Practice,
    counted: dict[tuple[int, int], Submission],
    user_id: int,
) -> list[TaskOutcome]:
    """What the draft comment says about each task of the student."""
    outcomes = []
    for number, task in enumerate(practice.live_tasks, 1):
        sub = counted.get((user_id, task.id))
        if sub is None:
            outcomes.append(TaskOutcome(number, False, 0, 0, False, []))
            continue
        verdicts = [run.verdict for run in sub.runs]
        analysis = session.get(Analysis, sub.id)
        forbidden = [
            f["text"].removeprefix("Запрещено: ")
            for f in (analysis.findings if analysis else [])
            if f["kind"] == "forbidden"
        ]
        outcomes.append(
            TaskOutcome(
                number,
                True,
                verdicts.count("OK"),
                len(verdicts),
                sub.status == "error",
                forbidden,
            )
        )
    return outcomes


async def run_once(
    session: Session, sandbox: Sandbox, analyze: Analyze | None = None
) -> bool:
    """Take one due queued run and process it; False when there was none."""
    now = datetime.now(UTC)
    batch = session.scalars(
        select(BatchRun)
        .where(BatchRun.status == "queued", BatchRun.scheduled_at <= now)
        .order_by(BatchRun.scheduled_at, BatchRun.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).first()
    if batch is None:
        session.rollback()
        return False
    batch.status = "running"
    batch.started_at = now
    session.commit()
    batch_id = batch.id

    try:
        await process_batch(session, sandbox, batch, analyze)
        if batch.status != "failed":
            batch.status = "done"
    except Exception:
        # roll back first: reading batch.id in a session that needs a rollback
        # raises again and would leave the run "running" for good
        session.rollback()
        log.exception("batch %s failed", batch_id)
        batch.status = "failed"
        batch.error = "прогон прервался, запустите ещё раз"
    batch.finished_at = datetime.now(UTC)
    session.commit()
    return True


def on_start(session: Session) -> None:
    """The worker may start before the app: it brings the schema up to the models
    as the app does, or every query of tasks fails on an old table."""
    sync_schema(session.connection())
    requeue_interrupted(session)


def requeue_interrupted(session: Session) -> None:
    """Runs left `running` by a killed worker go back to the queue; their
    results were rolled back and judged submissions are skipped on rerun."""
    session.execute(
        update(BatchRun).where(BatchRun.status == "running").values(status="queued")
    )
    session.commit()


async def _loop() -> None:
    sandbox = get_sandbox(get_settings(), worker=True)
    # rules, similar works and AI signs for the report, after judging
    analyze = Analyzer()
    requeued = False
    while True:
        try:
            with SessionLocal() as session:
                if not requeued:
                    on_start(session)
                    requeued = True
                busy = await run_once(session, sandbox, analyze)
        except Exception:
            # e.g. the database is not up yet or tables are not created by app
            log.exception("queue poll failed")
            busy = False
        if not busy:
            await asyncio.sleep(POLL_SECONDS)


# a student waits for the examples: look often, the check itself is one sandbox call
EXAMPLES_POLL_SECONDS = 1.0


async def _examples_loop(sandbox: Sandbox, parallel: int) -> None:
    """Statement examples of new submissions, at most `parallel` at a time."""
    requeued = False
    while True:
        try:
            if not requeued:
                with SessionLocal() as session:
                    # it may get here before _loop: without example_checks it
                    # would log an error every second
                    sync_schema(session.connection())
                    examples.requeue_interrupted(session)
                requeued = True
            done = await examples.run_examples_once(sandbox, parallel)
        except Exception:
            log.exception("examples poll failed")
            done = 0
        if not done:
            await asyncio.sleep(EXAMPLES_POLL_SECONDS)


async def _main() -> None:
    """Nightly batches and the examples of new submissions, side by side: a long
    batch does not hold up the feedback a student is waiting for."""
    settings = get_settings()
    await asyncio.gather(
        _loop(),
        # the batches' Jobe instance: one gate for both loops, or together with the
        # app they start more programs at once than Jobe has users
        _examples_loop(get_sandbox(settings, worker=True), settings.examples_parallel),
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    # request URLs at INFO would put the Moodle token in the log
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(_main())


if __name__ == "__main__":
    main()
