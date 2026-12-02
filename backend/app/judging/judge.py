from sqlalchemy import select
from sqlalchemy.orm import Session

from app.judging.compare import verdict_for
from app.models import Submission, TestRun
from app.sandbox.base import Limits, RunResult, Sandbox

# what a failed test keeps of the work's output for the teacher, as of a test answer
OUTPUT_MAX = 64 * 1024


def _output(verdict: str, result: RunResult) -> str | None:
    """What explains a failed test: the printed answer, the error, the compiler's
    message; nothing for a passed one (its output is the answer)."""
    if verdict == "OK":
        return None
    if verdict == "CE":
        text = result.compile_output
    elif verdict == "RE":
        text = result.stderr or result.stdout
    else:
        text = result.stdout
    return text[:OUTPUT_MAX]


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
    runs = []
    compiler_said = False
    for test, result in zip(tests, results, strict=True):
        verdict = verdict_for(result, test.expected)
        output = _output(verdict, result)
        if verdict == "CE":
            # the same message for every test: kept at the first one only
            output, compiler_said = (None if compiler_said else output), True
        runs.append(
            TestRun(
                submission=sub,
                test_id=test.id,
                verdict=verdict,
                time_ms=result.time_ms,
                memory_kb=result.memory_kb,
                output=output,
            )
        )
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
