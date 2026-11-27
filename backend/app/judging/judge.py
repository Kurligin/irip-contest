from sqlalchemy import select
from sqlalchemy.orm import Session

from app.judging.compare import verdict_for
from app.models import Submission, TestRun
from app.sandbox.base import Limits, Sandbox


async def judge_submission(
    session: Session, sandbox: Sandbox, sub: Submission
) -> list[TestRun]:
    """Run the submission on every valid test of its task in one sandbox call.

    A judged submission whose runs cover exactly the current valid tests is not
    run again. Sandbox errors propagate; old runs stay until a run succeeds.
    """
    tests = [t for t in sub.task.tests if t.valid]
    if sub.status == "judged" and {r.test_id for r in sub.runs} == {
        t.id for t in tests
    }:
        return list(sub.runs)

    results = []
    if tests:
        limits = Limits(time_ms=sub.task.time_limit_ms, memory_mb=sub.task.memory_mb)
        results = await sandbox.run_many(
            sub.lang, sub.source, [t.input for t in tests], limits
        )

    for old in list(sub.runs):
        session.delete(old)
    session.flush()
    session.expire(sub, ["runs"])
    runs = [
        TestRun(
            submission=sub,
            test_id=test.id,
            verdict=verdict_for(result, test.expected),
            time_ms=result.time_ms,
            memory_kb=result.memory_kb,
        )
        for test, result in zip(tests, results, strict=True)
    ]
    session.add_all(runs)
    sub.status = "judged"
    return runs


def invalidate_task_runs(session: Session, task_id: int) -> None:
    """Forget the verdicts of a task so the next batch reruns its submissions;
    call after editing its tests, the reference or the limits."""
    subs = session.scalars(
        select(Submission).where(Submission.task_id == task_id)
    ).all()
    for sub in subs:
        for run in list(sub.runs):
            session.delete(run)
        sub.status = "uploaded"
    session.flush()
    for sub in subs:
        session.expire(sub, ["runs"])
