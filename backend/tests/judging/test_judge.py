"""What a judged test keeps for the teacher: the student's output where it failed."""

import pytest
from sqlalchemy.orm import Session

from app.judging.judge import OUTPUT_MAX, judge_submission
from app.models import Course, Practice, Submission, Task, TestCase, User
from app.sandbox.base import RunResult
from tests.test_testgen import FakeSandbox, ok


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _submission(session: Session, inputs: list[tuple[str, str]]) -> Submission:
    practice = Practice(
        course=Course(lti_context_id="c"), lti_resource_link_id="r", title="P"
    )
    task = Task(practice=practice, position=1, title="T", max_score=1)
    task.tests = [
        TestCase(position=i, kind="custom", input=stdin, expected=answer)
        for i, (stdin, answer) in enumerate(inputs, 1)
    ]
    user = User(name="s")
    sub = Submission(user=user, task=task, lang="python", source="code")
    session.add(sub)
    session.flush()
    return sub


def run(status: str, stdout: str = "", stderr: str = "", compile_output: str = ""):
    return RunResult(status, stdout, stderr, compile_output, 10, 1000, 20)  # type: ignore[arg-type]


@pytest.mark.anyio
async def test_output_kept_where_the_test_failed(session: Session) -> None:
    sub = _submission(
        session, [("1\n", "1\n"), ("2\n", "4\n"), ("3\n", "9\n"), ("4\n", "16\n")]
    )
    sandbox = FakeSandbox(
        {
            "code": {
                "1\n": ok("1\n"),
                "2\n": ok("5\n"),
                "3\n": run("re", stdout="", stderr="ZeroDivisionError"),
                "4\n": run("tle", stdout="partial"),
            }
        }
    )

    runs = await judge_submission(session, sandbox, sub)

    assert [r.verdict for r in runs] == ["OK", "WA", "RE", "TLE"]
    # passed: the output is the answer; wrong: what it printed; crashed: why
    assert [r.output for r in runs] == [None, "5\n", "ZeroDivisionError", "partial"]


@pytest.mark.anyio
async def test_compile_error_kept_once(session: Session) -> None:
    """The compiler says the same for every test: kept at the first one only."""
    sub = _submission(session, [("1\n", "1\n"), ("2\n", "4\n")])
    ce = run("ce", compile_output="error: x")
    sandbox = FakeSandbox({"code": {"1\n": ce, "2\n": ce}})

    runs = await judge_submission(session, sandbox, sub)

    assert [(r.verdict, r.output) for r in runs] == [("CE", "error: x"), ("CE", None)]


@pytest.mark.anyio
async def test_output_not_loaded_with_the_runs(session: Session) -> None:
    """Reports and snapshots read sub.runs for every student: the output (up to
    64 KB a test) waits until a work page asks for it."""
    from sqlalchemy import inspect

    sub = _submission(session, [("1\n", "1\n")])
    sandbox = FakeSandbox({"code": {"1\n": ok("5\n")}})
    await judge_submission(session, sandbox, sub)
    session.commit()
    session.expire_all()

    loaded = session.get(Submission, sub.id)
    assert loaded is not None
    [r] = loaded.runs
    assert "output" in inspect(r).unloaded
    assert r.output == "5\n"  # still there when asked


@pytest.mark.anyio
async def test_long_output_is_cut(session: Session) -> None:
    sub = _submission(session, [("1\n", "1\n")])
    sandbox = FakeSandbox({"code": {"1\n": ok("7" * (OUTPUT_MAX + 5))}})

    [r] = await judge_submission(session, sandbox, sub)

    assert r.output == "7" * OUTPUT_MAX
