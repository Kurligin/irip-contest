"""Batch runs: a table of runs in the app database polled by the worker process."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.judging.grade import pick_counted, task_score
from app.judging.judge import judge_submission
from app.models import (
    BatchRun,
    Grade,
    GroupSettings,
    Membership,
    Practice,
    Submission,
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
    """None — run now (always a new run); a time moves the queued run or adds one."""
    if at is not None:
        queued = session.scalars(
            select(BatchRun).where(
                BatchRun.practice_id == practice_id,
                BatchRun.group_id == group_id,
                BatchRun.status == "queued",
            )
        ).first()
        if queued is not None:
            queued.scheduled_at = at
            return queued
    batch = BatchRun(
        practice_id=practice_id,
        group_id=group_id,
        scheduled_at=at or datetime.now(UTC),
    )
    session.add(batch)
    session.flush()
    return batch


def plan_nightly(session: Session, practice_id: int, group_id: int) -> BatchRun | None:
    """Queue the night run after the group deadline; call on every settings change."""
    gs = session.get(GroupSettings, (practice_id, group_id))
    if gs is None or gs.deadline is None:
        return None
    settings = get_settings()
    hour = settings.run_hour if gs.run_hour is None else gs.run_hour
    at = next_run_at(gs.deadline, hour, settings.tz)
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
    user_ids = session.scalars(
        select(Membership.user_id).where(Membership.group_id == batch.group_id)
    ).all()

    counted: dict[tuple[int, int], Submission] = {}
    to_judge: list[Submission] = []
    for user_id in user_ids:
        for task in practice.tasks:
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

    if analyze is not None:
        for sub in to_judge:
            await analyze(session, sub)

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
        task_scores = {
            str(task.id): scores[sub.id]
            for task in practice.tasks
            if (sub := counted.get((user_id, task.id))) and sub.id in scores
        }
        grade.task_scores = task_scores
        grade.prelim_score = (
            round(sum(task_scores.values()), 2) if task_scores else None
        )
        grade.prelim_comment = ""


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

    try:
        await process_batch(session, sandbox, batch, analyze)
        batch.status = "done"
    except Exception as exc:
        log.exception("batch %s failed", batch.id)
        session.rollback()
        batch.status = "failed"
        batch.error = f"{type(exc).__name__}: {exc}"
    batch.finished_at = datetime.now(UTC)
    session.commit()
    return True


async def _loop() -> None:
    sandbox = get_sandbox(get_settings())
    while True:
        try:
            with SessionLocal() as session:
                busy = await run_once(session, sandbox)
        except Exception:
            # e.g. the database is not up yet or tables are not created by app
            log.exception("queue poll failed")
            busy = False
        if not busy:
            await asyncio.sleep(POLL_SECONDS)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(_loop())


if __name__ == "__main__":
    main()
