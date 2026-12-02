"""The statement examples run right after a submission: quick feedback, no grade."""

import pytest
from sqlalchemy.orm import Session

from app.judging.examples import (
    claim_checks,
    enqueue,
    run_check,
)
from app.models import (
    Course,
    ExampleCheck,
    Practice,
    Submission,
    Task,
    TestCase,
    TestRun,
    User,
)
from app.sandbox.base import Limits, RunResult
from tests.test_testgen import FakeSandbox, ok


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _task(session: Session) -> Task:
    practice = Practice(
        course=Course(lti_context_id="c"), lti_resource_link_id="r", title="P"
    )
    task = Task(
        practice=practice,
        position=1,
        title="Сумма",
        max_score=1,
        time_limit_ms=1500,
        memory_mb=128,
    )
    task.tests = [
        TestCase(position=1, kind="example", input="1 2\n", expected="3\n"),
        TestCase(position=2, kind="example", input="2 2\n", expected="4\n"),
        TestCase(position=3, kind="killer", input="big\n", expected="9\n"),
    ]
    session.add(task)
    session.flush()
    return task


def _submit(session: Session, task: Task, source: str, user: User | None = None):
    sub = Submission(
        user=user or User(name="s"), task=task, lang="python312", source=source
    )
    session.add(sub)
    session.flush()
    return sub, enqueue(session, sub)


def crash(status: str) -> RunResult:
    return RunResult(status, "", "", "", 10, 1000, 20)  # type: ignore[arg-type]


@pytest.mark.anyio
async def test_all_examples_pass(session: Session) -> None:
    task = _task(session)
    sub, check = _submit(session, task, "ok")
    sandbox = FakeSandbox({"ok": {"1 2\n": ok("3\n"), "2 2\n": ok("4\n")}})

    await run_check(session, sandbox, check)

    assert (check.status, check.outcome, check.failed_example) == (
        "done",
        "passed",
        None,
    )
    # only the examples ran, with the task's limits and the submission's variant
    [(lang, _, stdins, limits)] = sandbox.calls
    assert (lang, stdins, limits) == (
        "python312",
        ["1 2\n", "2 2\n"],
        Limits(1500, 128),
    )
    # the nightly run is untouched: no verdicts, still waiting
    assert session.query(TestRun).count() == 0 and sub.status == "uploaded"


@pytest.mark.anyio
async def test_wrong_answer_names_the_example(session: Session) -> None:
    task = _task(session)
    _, check = _submit(session, task, "wa")
    sandbox = FakeSandbox({"wa": {"1 2\n": ok("3\n"), "2 2\n": ok("5\n")}})

    await run_check(session, sandbox, check)

    assert (check.outcome, check.failed_example) == ("failed", 2)


@pytest.mark.anyio
async def test_compile_error(session: Session) -> None:
    task = _task(session)
    _, check = _submit(session, task, "ce")
    sandbox = FakeSandbox({"ce": {"1 2\n": crash("ce"), "2 2\n": crash("ce")}})

    await run_check(session, sandbox, check)

    assert (check.outcome, check.failed_example) == ("ce", None)


@pytest.mark.anyio
async def test_sandbox_down_is_said_so(session: Session) -> None:
    task = _task(session)
    _, check = _submit(session, task, "x")
    sandbox = FakeSandbox({"x": {"1 2\n": crash("internal"), "2 2\n": ok("4\n")}})

    await run_check(session, sandbox, check)

    assert (check.status, check.outcome) == ("done", "unavailable")


def test_new_submission_cancels_the_waiting_check(session: Session) -> None:
    task = _task(session)
    user = User(name="s")
    _, first = _submit(session, task, "v1", user)
    _, second = _submit(session, task, "v2", user)
    other_sub, other = _submit(session, task, "v3")  # another student

    assert first.status == "cancelled"
    assert second.status == "queued" and other.status == "queued"


def test_no_examples_no_check(session: Session) -> None:
    task = _task(session)
    for t in task.tests:
        t.kind = "easy"
    _, check = _submit(session, task, "x")
    assert check is None


def test_draft_task_no_check(session: Session) -> None:
    """The teacher tries a draft out: no examples queue for it, as no nightly run."""
    task = _task(session)
    task.draft = True
    _, check = _submit(session, task, "x")
    assert check is None
    assert session.query(ExampleCheck).count() == 0


def test_claims_at_most_the_limit_oldest_first(session: Session) -> None:
    task = _task(session)
    checks = [_submit(session, task, f"s{i}")[1] for i in range(3)]
    session.commit()

    claimed = claim_checks(session, limit=2)

    assert [c.submission_id for c in claimed] == [
        checks[0].submission_id,
        checks[1].submission_id,
    ]
    assert [c.status for c in checks] == ["running", "running", "queued"]
    # the next claim takes only what is free: two are still running
    assert claim_checks(session, limit=2) == []


def test_example_check_is_its_own_table(session: Session) -> None:
    assert ExampleCheck.__tablename__ == "example_checks"


@pytest.mark.anyio
async def test_worker_runs_no_more_than_the_limit(session: Session) -> None:
    from contextlib import nullcontext

    from app.judging.examples import run_examples_once

    task = _task(session)
    checks = [_submit(session, task, "ok")[1] for _ in range(3)]
    session.commit()
    sandbox = FakeSandbox({"ok": {"1 2\n": ok("3\n"), "2 2\n": ok("4\n")}})

    done = await run_examples_once(
        sandbox, parallel=2, make_session=lambda: nullcontext(session)
    )

    assert done == 2
    assert [c.status for c in checks] == ["done", "done", "queued"]
    assert len(sandbox.calls) == 2  # one sandbox call per submission


@pytest.mark.anyio
async def test_any_failure_finishes_the_check(session: Session) -> None:
    """A check left running would hold its place in the queue until a restart."""

    class Broken:
        async def run_many(self, *args: object) -> list[RunResult]:
            raise RuntimeError("unexpected")

    task = _task(session)
    _, check = _submit(session, task, "x")

    await run_check(session, Broken(), check)  # type: ignore[arg-type]

    assert (check.status, check.outcome) == ("done", "unavailable")


def test_queueing_does_not_load_every_test(session: Session) -> None:
    """A killer is up to ~4 MB: a submission must not pull the task's tests."""
    from sqlalchemy import inspect

    task = _task(session)
    session.commit()
    session.expire(task)
    sub = Submission(user=User(name="s"), task=task, lang="python312", source="x")
    session.add(sub)
    session.flush()

    assert enqueue(session, sub) is not None
    assert "tests" in inspect(task).unloaded


@pytest.mark.anyio
async def test_example_numbered_as_in_the_statement(session: Session) -> None:
    """The reference fails example 1, so it is not run; the student still reads
    «пример 2» for the second one."""
    task = _task(session)
    task.tests[0].valid = False
    _, check = _submit(session, task, "wa")
    sandbox = FakeSandbox({"wa": {"2 2\n": ok("5\n")}})

    await run_check(session, sandbox, check)

    assert (check.outcome, check.failed_example) == ("failed", 2)
