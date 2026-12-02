"""The statement examples right after a submission.

As agreed in docs/tasks/2026-12-03-georgiy.md, part 2.

One sandbox call per submission, only the example tests, the task's limits: the
student learns at once that the work compiles and passes them. The full run stays
nightly; nothing here touches grades, the journal or TestRun. The worker runs the
queue, at most `examples_parallel` checks at a time for the whole service; a new
submission of the same task cancels the one still waiting.
"""

import asyncio
import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.judging.compare import verdict_for
from app.models import ExampleCheck, Submission, TestCase
from app.sandbox.base import Limits, Sandbox, SandboxUnavailable

log = logging.getLogger("app.judging.examples")


def _examples(sub: Submission) -> list[TestCase]:
    """The statement examples the reference agrees with, in statement order."""
    return sorted(
        (t for t in sub.task.tests if t.kind == "example" and t.valid),
        key=lambda t: t.position,
    )


def enqueue(session: Session, sub: Submission) -> ExampleCheck | None:
    """Queue the examples of a new submission; the student's waiting check of the
    same task is cancelled. None when the task has no examples. Not committed."""
    if not _examples(sub):
        return None
    older = select(Submission.id).where(
        Submission.user_id == sub.user_id,
        Submission.task_id == sub.task_id,
        Submission.id != sub.id,
    )
    session.execute(
        update(ExampleCheck)
        .where(ExampleCheck.status == "queued", ExampleCheck.submission_id.in_(older))
        .values(status="cancelled")
        .execution_options(synchronize_session="fetch")
    )
    check = ExampleCheck(submission_id=sub.id, status="queued")
    session.add(check)
    session.flush()
    return check


def claim_checks(session: Session, limit: int) -> list[ExampleCheck]:
    """Take the oldest waiting checks, so that at most `limit` run at once."""
    running = session.scalar(
        select(func.count()).where(ExampleCheck.status == "running")
    )
    free = limit - (running or 0)
    if free <= 0:
        return []
    checks = list(
        session.scalars(
            select(ExampleCheck)
            .where(ExampleCheck.status == "queued")
            .order_by(ExampleCheck.created_at, ExampleCheck.submission_id)
            .limit(free)
        )
    )
    for check in checks:
        check.status = "running"
    session.commit()
    return checks


async def run_check(session: Session, sandbox: Sandbox, check: ExampleCheck) -> None:
    """Run one check and store its outcome; a sandbox failure is an outcome too."""
    sub = check.submission
    tests = _examples(sub)
    try:
        results = await sandbox.run_many(
            sub.lang,
            sub.source,
            [t.input for t in tests],
            Limits(time_ms=sub.task.time_limit_ms, memory_mb=sub.task.memory_mb),
        )
        if any(r.status == "internal" for r in results):
            raise SandboxUnavailable("internal")
    except SandboxUnavailable:
        log.warning("examples of submission %s: sandbox unavailable", sub.id)
        check.outcome, check.failed_example = "unavailable", None
    else:
        verdicts = [
            verdict_for(r, t.expected) for t, r in zip(tests, results, strict=True)
        ]
        failed = next((i for i, v in enumerate(verdicts, 1) if v != "OK"), None)
        if "CE" in verdicts:
            check.outcome, check.failed_example = "ce", None
        elif failed is not None:
            check.outcome, check.failed_example = "failed", failed
        else:
            check.outcome, check.failed_example = "passed", None
    check.status, check.finished_at = "done", datetime.now(UTC)
    session.commit()


async def run_examples_once(
    sandbox: Sandbox,
    parallel: int,
    make_session: Callable[[], AbstractContextManager[Session]] = SessionLocal,
) -> int:
    """Claim up to `parallel` waiting checks and run them side by side, each in its
    own session; the number of checks run."""
    with make_session() as session:
        ids = [c.submission_id for c in claim_checks(session, parallel)]

    async def one(submission_id: int) -> None:
        with make_session() as session:
            check = session.get(ExampleCheck, submission_id)
            if check is not None:
                await run_check(session, sandbox, check)

    await asyncio.gather(*(one(i) for i in ids))
    return len(ids)


def requeue_interrupted(session: Session) -> None:
    """Checks left `running` by a killed worker go back to the queue."""
    session.execute(
        update(ExampleCheck)
        .where(ExampleCheck.status == "running")
        .values(status="queued")
    )
    session.commit()
