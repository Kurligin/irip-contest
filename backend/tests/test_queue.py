import asyncio
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.judging.judge import invalidate_task_runs
from app.models import (
    BatchRun,
    Course,
    Grade,
    Group,
    GroupSettings,
    Membership,
    Practice,
    Submission,
    Task,
    TestCase,
    TestRun,
    User,
)
from app.queue import (
    next_run_at,
    plan_nightly,
    process_batch,
    requeue_interrupted,
    run_once,
    schedule_batch,
)
from app.sandbox.base import Limits, RunResult

MSK = ZoneInfo("Europe/Moscow")
# в будущем: прошедший срок переносит ночной прогон на завтра
DEADLINE = datetime(2036, 11, 30, 8, 0, tzinfo=MSK)


class FakeSandbox:
    """Source is verdict codes, one per test ("OK WA TLE"); "BIG" means bad limits."""

    name = "fake"

    def __init__(self) -> None:
        self.calls = 0
        self.active = 0
        self.max_active = 0

    def languages(self) -> list[str]:
        return ["python"]

    async def run_many(
        self, lang: str, source: str, stdins: list[str], limits: Limits
    ) -> list[RunResult]:
        if source == "BIG":
            raise ValueError("limits above the stand maximum")
        self.calls += 1
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        await asyncio.sleep(0.01)
        self.active -= 1
        codes = source.split()
        assert len(codes) == len(stdins)
        return [_result(code) for code in codes]


def _result(code: str) -> RunResult:
    status = {"OK": "ok", "WA": "ok", "TLE": "tle", "IE": "internal"}[code]
    stdout = "1" if code == "OK" else "0"
    return RunResult(status, stdout, "", "", 10, 100, 20)  # type: ignore[arg-type]


def _practice(
    session: Session, max_scores: tuple[float, ...]
) -> tuple[Practice, Group]:
    course = Course(lti_context_id="c1")
    group = Group(course=course, moodle_group_id=1, name="G1")
    practice = Practice(course=course, lti_resource_link_id="r1", title="P")
    for pos, max_score in enumerate(max_scores):
        task = Task(
            practice=practice, position=pos, title=f"T{pos}", max_score=max_score
        )
        for n in range(2):
            task.tests.append(
                TestCase(position=n, kind="easy", input="x", expected="1")
            )
    session.add_all([course, group, practice])
    session.flush()
    return practice, group


def _student(session: Session, group: Group, n: int) -> User:
    user = User(lti_sub=f"s{n}", name=f"S{n}")
    session.add(user)
    session.flush()
    session.add(Membership(user_id=user.id, group_id=group.id))
    return user


def _submit(
    session: Session, user: User, task: Task, codes: str, at: datetime | None = None
) -> Submission:
    sub = Submission(
        user=user,
        task=task,
        lang="python",
        source=codes,
        created_at=at or DEADLINE - timedelta(days=1),
    )
    session.add(sub)
    session.flush()
    return sub


def _grade(session: Session, user: User, practice: Practice) -> Grade:
    return session.scalars(
        select(Grade).where(Grade.user_id == user.id, Grade.practice_id == practice.id)
    ).one()


def _run(
    session: Session, sandbox: FakeSandbox, practice: Practice, group: Group
) -> None:
    batch = schedule_batch(session, practice.id, group.id, None)
    asyncio.run(process_batch(session, sandbox, batch))
    session.flush()


def test_next_run_at_after_deadline() -> None:
    # Monday 08:00 -> Tuesday 03:00
    assert next_run_at(DEADLINE, 3, "Europe/Moscow") == datetime(
        2036, 12, 1, 3, 0, tzinfo=MSK
    )


def test_next_run_at_deadline_before_3am() -> None:
    deadline = datetime(2026, 11, 30, 1, 0, tzinfo=MSK)
    assert next_run_at(deadline, 3, "Europe/Moscow") == datetime(
        2026, 11, 30, 3, 0, tzinfo=MSK
    )


def test_next_run_at_exactly_run_hour_goes_to_next_day() -> None:
    deadline = datetime(2026, 11, 30, 3, 0, tzinfo=MSK)
    assert next_run_at(deadline, 3, "Europe/Moscow") == datetime(
        2026, 12, 1, 3, 0, tzinfo=MSK
    )


def test_batch_writes_prelim_scores(session: Session) -> None:
    practice, group = _practice(session, (2.0, 3.0))
    t1, t2 = practice.tasks
    a, b = _student(session, group, 1), _student(session, group, 2)
    _submit(session, a, t1, "OK OK")
    _submit(session, a, t2, "OK WA")
    _submit(session, b, t1, "WA WA")
    _submit(session, b, t2, "OK OK")

    _run(session, FakeSandbox(), practice, group)

    ga, gb = _grade(session, a, practice), _grade(session, b, practice)
    assert ga.task_scores == {str(t1.id): 2.0, str(t2.id): 1.5}
    assert ga.prelim_score == 3.5
    assert gb.task_scores == {str(t1.id): 0.0, str(t2.id): 3.0}
    assert gb.prelim_score == 3.0
    assert ga.prelim_comment == "Засчитано всё, кроме 2 (тесты 1 из 2)."
    assert gb.prelim_comment == "Засчитано всё, кроме 1 (тесты 0 из 2)."
    assert {s.status for s in session.scalars(select(Submission))} == {"judged"}
    verdicts = [r.verdict for r in session.scalars(select(TestRun))]
    assert sorted(verdicts) == ["OK"] * 5 + ["WA"] * 3


def test_locked_grade_untouched(session: Session) -> None:
    practice, group = _practice(session, (2.0,))
    a = _student(session, group, 1)
    _submit(session, a, practice.tasks[0], "OK OK")
    session.add(
        Grade(
            user_id=a.id, practice_id=practice.id, locked_in_person=True, final_score=5
        )
    )
    session.flush()

    _run(session, FakeSandbox(), practice, group)

    g = _grade(session, a, practice)
    assert g.final_score == 5
    assert g.prelim_score is None
    assert g.prelim_comment is None
    assert g.task_scores == {}


def test_late_submission_judged_and_marked(session: Session) -> None:
    practice, group = _practice(session, (2.0,))
    session.add(
        GroupSettings(practice_id=practice.id, group_id=group.id, deadline=DEADLINE)
    )
    a = _student(session, group, 1)
    task = practice.tasks[0]
    on_time = _submit(session, a, task, "OK WA")
    late = _submit(session, a, task, "OK OK", at=DEADLINE + timedelta(hours=1))

    _run(session, FakeSandbox(), practice, group)

    assert late.late and not on_time.late
    assert late.status == "judged" and len(late.runs) == 2
    assert _grade(session, a, practice).prelim_score == 1.0


def test_rerun_skips_unchanged(session: Session) -> None:
    practice, group = _practice(session, (2.0,))
    a = _student(session, group, 1)
    _submit(session, a, practice.tasks[0], "OK WA")
    _run(session, FakeSandbox(), practice, group)

    again = FakeSandbox()
    _run(session, again, practice, group)

    assert again.calls == 0
    assert _grade(session, a, practice).prelim_score == 1.0


def test_rerun_after_tests_changed(session: Session) -> None:
    practice, group = _practice(session, (2.0,))
    a = _student(session, group, 1)
    sub = _submit(session, a, practice.tasks[0], "OK WA")
    _run(session, FakeSandbox(), practice, group)

    practice.tasks[0].tests[1].valid = False
    sub.source = "OK"
    again = FakeSandbox()
    _run(session, again, practice, group)

    assert again.calls == 1
    assert [r.verdict for r in sub.runs] == ["OK"]
    assert _grade(session, a, practice).prelim_score == 2.0


def test_parallel_limit(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "max_parallel", 2)
    practice, group = _practice(session, (2.0,))
    for n in range(5):
        _submit(session, _student(session, group, n), practice.tasks[0], "OK OK")
    sandbox = FakeSandbox()

    _run(session, sandbox, practice, group)

    assert sandbox.calls == 5
    assert sandbox.max_active == 2


def test_sandbox_error_marks_submission_and_batch_goes_on(session: Session) -> None:
    practice, group = _practice(session, (2.0, 3.0))
    t1, t2 = practice.tasks
    a = _student(session, group, 1)
    big = _submit(session, a, t1, "BIG")
    ie = _submit(session, a, t2, "OK IE")
    b = _student(session, group, 2)
    _submit(session, b, t1, "OK OK")

    _run(session, FakeSandbox(), practice, group)

    assert big.status == "error" and ie.status == "error"
    ga = _grade(session, a, practice)
    assert ga.task_scores == {} and ga.prelim_score is None
    assert _grade(session, b, practice).prelim_score == 2.0


def test_plan_nightly_follows_deadline(session: Session) -> None:
    practice, group = _practice(session, (2.0,))
    assert plan_nightly(session, practice.id, group.id) is None
    gs = GroupSettings(practice_id=practice.id, group_id=group.id, deadline=DEADLINE)
    session.add(gs)
    first = plan_nightly(session, practice.id, group.id)
    assert first is not None
    assert first.scheduled_at == datetime(2036, 12, 1, 3, 0, tzinfo=MSK)

    gs.deadline = DEADLINE + timedelta(days=2)
    gs.run_hour = 4
    again = plan_nightly(session, practice.id, group.id)

    assert again is first
    assert first.scheduled_at == datetime(2036, 12, 3, 4, 0, tzinfo=MSK)
    assert len(session.scalars(select(BatchRun)).all()) == 1


def test_run_once_takes_due_batch(session: Session) -> None:
    practice, group = _practice(session, (2.0,))
    a = _student(session, group, 1)
    _submit(session, a, practice.tasks[0], "OK OK")
    future = schedule_batch(
        session, practice.id, group.id, datetime.now(UTC) + timedelta(hours=1)
    )
    now = schedule_batch(session, practice.id, group.id, None)
    session.commit()

    assert asyncio.run(run_once(session, FakeSandbox())) is True
    assert asyncio.run(run_once(session, FakeSandbox())) is False

    assert now.status == "done" and now.finished_at is not None
    assert future.status == "queued"
    assert _grade(session, a, practice).prelim_score == 2.0


class DownSandbox(FakeSandbox):
    async def run_many(
        self, lang: str, source: str, stdins: list[str], limits: Limits
    ) -> list[RunResult]:
        return [_result("IE") for _ in stdins]


def test_run_once_marks_failed_when_every_run_errs(session: Session) -> None:
    practice, group = _practice(session, (2.0,))
    _submit(session, _student(session, group, 1), practice.tasks[0], "OK OK")
    batch = schedule_batch(session, practice.id, group.id, None)
    session.commit()

    assert asyncio.run(run_once(session, DownSandbox())) is True
    assert batch.status == "failed"
    assert batch.error == "ошибок песочницы: 1"


def test_sandbox_outage_keeps_previous_task_score(session: Session) -> None:
    practice, group = _practice(session, (2.0, 3.0))
    a = _student(session, group, 1)
    t1, t2 = practice.tasks
    _submit(session, a, t1, "OK OK")
    _submit(session, a, t2, "OK OK")
    _run(session, FakeSandbox(), practice, group)
    grade = _grade(session, a, practice)
    assert grade.prelim_score == 5.0

    # the teacher adds a test to the second task while the sandbox is down
    t2.tests.append(TestCase(position=5, kind="custom", input="x", expected="1"))
    session.flush()
    batch = schedule_batch(session, practice.id, group.id, None)
    asyncio.run(process_batch(session, DownSandbox(), batch))

    assert grade.task_scores == {str(t1.id): 2.0, str(t2.id): 3.0}
    assert grade.prelim_score == 5.0
    assert batch.error == "ошибок песочницы: 1"
    assert batch.status != "failed"


def test_analyze_error_does_not_fail_batch(session: Session) -> None:
    practice, group = _practice(session, (2.0,))
    a = _student(session, group, 1)
    sub = _submit(session, a, practice.tasks[0], "OK OK")
    batch = schedule_batch(session, practice.id, group.id, None)
    session.commit()

    async def broken(_: Session, __: Submission) -> None:
        raise RuntimeError("analysis broke")

    assert asyncio.run(run_once(session, FakeSandbox(), analyze=broken)) is True
    assert batch.status == "done" and batch.error is None
    assert [r.verdict for r in sub.runs] == ["OK", "OK"]
    assert _grade(session, a, practice).prelim_score == 2.0


def test_plan_nightly_leaves_run_now_alone(session: Session) -> None:
    practice, group = _practice(session, (2.0,))
    now_run = schedule_batch(session, practice.id, group.id, None)
    when = now_run.scheduled_at
    session.add(
        GroupSettings(practice_id=practice.id, group_id=group.id, deadline=DEADLINE)
    )
    night = plan_nightly(session, practice.id, group.id)

    assert night is not None and night is not now_run and night.nightly
    assert now_run.scheduled_at == when and not now_run.nightly


def test_plan_nightly_drops_run_when_deadline_removed(session: Session) -> None:
    practice, group = _practice(session, (2.0,))
    gs = GroupSettings(practice_id=practice.id, group_id=group.id, deadline=DEADLINE)
    session.add(gs)
    assert plan_nightly(session, practice.id, group.id) is not None
    now_run = schedule_batch(session, practice.id, group.id, None)

    gs.deadline = None
    assert plan_nightly(session, practice.id, group.id) is None
    session.flush()
    assert session.scalars(select(BatchRun)).all() == [now_run]


def test_requeue_interrupted(session: Session) -> None:
    practice, group = _practice(session, (2.0,))
    done = schedule_batch(session, practice.id, group.id, None)
    done.status = "done"
    batch = schedule_batch(session, practice.id, group.id, None)
    batch.status = "running"
    session.commit()

    requeue_interrupted(session)

    assert batch.status == "queued" and done.status == "done"


def test_worker_start_adds_draft_columns_before_the_app(session: Session) -> None:
    from sqlalchemy import inspect, text

    from app.queue import on_start

    # a tasks table from before drafts, the app not started yet
    session.execute(text("ALTER TABLE tasks DROP COLUMN draft_note"))
    session.execute(text("ALTER TABLE tasks DROP COLUMN draft"))
    session.commit()

    on_start(session)

    columns = {c["name"] for c in inspect(session.connection()).get_columns("tasks")}
    assert {"draft", "draft_note"} <= columns


def test_worker_start_brings_the_whole_schema_up(session: Session) -> None:
    """Not only drafts: the worker reads test runs and the examples queue too."""
    from sqlalchemy import inspect, text

    from app.queue import on_start

    session.execute(text("DROP TABLE example_checks"))
    session.execute(text("ALTER TABLE test_runs DROP COLUMN output"))
    session.execute(text("ALTER TABLE test_cases DROP COLUMN reference_output"))
    session.commit()

    on_start(session)

    db = inspect(session.connection())
    assert "example_checks" in db.get_table_names()
    assert "output" in {c["name"] for c in db.get_columns("test_runs")}
    assert "reference_output" in {c["name"] for c in db.get_columns("test_cases")}


def test_examples_loop_brings_the_schema_up_first(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It may poll before the batches loop has started: no example_checks table
    would be an error every second."""
    from contextlib import nullcontext

    from sqlalchemy import inspect, text

    from app import queue

    session.execute(text("DROP TABLE example_checks"))
    session.commit()

    async def stop(*args: object) -> int:
        raise asyncio.CancelledError  # out of the endless loop after one round

    monkeypatch.setattr(queue, "SessionLocal", lambda: nullcontext(session))
    monkeypatch.setattr(queue.examples, "run_examples_once", stop)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(queue._examples_loop(FakeSandbox(), 2))

    assert "example_checks" in inspect(session.connection()).get_table_names()


def test_student_counted_in_primary_group_only(session: Session) -> None:
    practice, first = _practice(session, (2.0,))
    second = Group(course_id=first.course_id, moodle_group_id=2, name="G2")
    session.add(second)
    session.flush()
    a = _student(session, first, 1)
    session.add(Membership(user_id=a.id, group_id=second.id))
    sub = _submit(session, a, practice.tasks[0], "OK OK", DEADLINE + timedelta(hours=1))
    # only the second group has a deadline, and the student is late there
    session.add(
        GroupSettings(practice_id=practice.id, group_id=second.id, deadline=DEADLINE)
    )
    session.flush()

    _run(session, FakeSandbox(), practice, second)
    assert sub.status == "uploaded" and not sub.late
    assert session.scalars(select(Grade)).all() == []

    _run(session, FakeSandbox(), practice, first)
    assert sub.status == "judged" and not sub.late


def test_invalidated_task_is_rerun(session: Session) -> None:
    practice, group = _practice(session, (2.0,))
    a = _student(session, group, 1)
    (task,) = practice.tasks
    sub = _submit(session, a, task, "WA WA")
    _run(session, FakeSandbox(), practice, group)
    assert [r.verdict for r in sub.runs] == ["WA", "WA"]

    # the teacher fixes `expected` of the same tests
    for test in task.tests:
        test.expected = "0"
    invalidate_task_runs(session, task.id)
    assert sub.status == "uploaded" and sub.runs == []

    again = FakeSandbox()
    _run(session, again, practice, group)
    assert again.calls == 1
    assert [r.verdict for r in sub.runs] == ["OK", "OK"]
    assert _grade(session, a, practice).prelim_score == 2.0


def test_worker_loop_passes_the_analyzer(monkeypatch: pytest.MonkeyPatch) -> None:
    import contextlib

    from app import queue
    from app.analysis.analyze import Analyzer

    seen = []

    async def first_poll(session: object, sandbox: object, analyze: object = None):
        seen.append(analyze)
        raise asyncio.CancelledError  # stop the endless loop after one poll

    monkeypatch.setattr(queue, "run_once", first_poll)
    monkeypatch.setattr(queue, "on_start", lambda session: None)
    monkeypatch.setattr(queue, "SessionLocal", lambda: contextlib.nullcontext())
    monkeypatch.setattr(queue, "get_sandbox", lambda settings, worker: FakeSandbox())
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(queue._loop())
    assert isinstance(seen[0], Analyzer)


def test_batch_with_the_analyzer_writes_analyses(session: Session) -> None:
    from app.analysis.analyze import Analyzer
    from app.models import Analysis

    practice, group = _practice(session, (5.0,))
    task = practice.tasks[0]
    users = [_student(session, group, n) for n in (1, 2)]
    subs = [_submit(session, user, task, "OK OK") for user in users]
    batch = schedule_batch(session, practice.id, group.id, None)
    asyncio.run(process_batch(session, FakeSandbox(), batch, Analyzer()))
    session.flush()
    analyses = [session.get(Analysis, sub.id) for sub in subs]
    assert all(a is not None for a in analyses)
    # the two identical works find each other
    assert [a.similar_to[0]["submission_id"] for a in analyses] == [
        subs[1].id,
        subs[0].id,
    ]


def test_db_error_in_one_analysis_keeps_the_batch(session: Session) -> None:
    from app.analysis.analyze import Analyzer
    from app.models import Analysis

    practice, group = _practice(session, (5.0,))
    task = practice.tasks[0]
    users = [_student(session, group, n) for n in (1, 2)]
    subs = [_submit(session, user, task, "OK OK") for user in users]
    good = Analyzer()

    async def analyze(session: Session, sub: Submission) -> None:
        if sub.id == subs[0].id:
            # a row of a missing submission: the flush fails on the foreign key
            session.add(Analysis(submission_id=10**6))
            session.flush()
        await good(session, sub)

    batch = schedule_batch(session, practice.id, group.id, None)
    batch.scheduled_at = datetime.now(UTC) - timedelta(minutes=1)
    session.commit()
    assert asyncio.run(run_once(session, FakeSandbox(), analyze))
    assert batch.status == "done"
    assert all(_grade(session, u, practice).task_scores for u in users)
    assert session.get(Analysis, subs[0].id) is None
    assert session.get(Analysis, subs[1].id) is not None


def test_failed_batch_is_marked_failed_not_left_running(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import queue
    from app.models import Analysis

    practice, group = _practice(session, (5.0,))

    async def broken(session: Session, *args: object) -> None:
        session.add(Analysis(submission_id=10**6))
        session.flush()

    monkeypatch.setattr(queue, "process_batch", broken)
    batch = schedule_batch(session, practice.id, group.id, None)
    batch.scheduled_at = datetime.now(UTC) - timedelta(minutes=1)
    session.commit()
    assert asyncio.run(run_once(session, FakeSandbox()))
    assert batch.status == "failed"
    assert batch.error == "прогон прервался, запустите ещё раз"


def test_draft_comment_names_tasks_not_counted(session: Session) -> None:
    practice, group = _practice(session, (5.0, 5.0, 5.0))
    first, second, third = practice.tasks
    user = _student(session, group, 1)
    _submit(session, user, first, "OK OK")
    _submit(session, user, second, "OK WA")
    _run(session, FakeSandbox(), practice, group)
    assert _grade(session, user, practice).prelim_comment == (
        "Засчитано всё, кроме 2 (тесты 1 из 2), 3 (не сдана)."
    )


def test_worker_runs_batches_and_examples_side_by_side() -> None:
    """Example checks have their own loop: a long nightly batch does not hold up
    the feedback a student is waiting for."""
    import asyncio
    from unittest import mock

    from app import queue as worker
    from app.config import get_settings

    started: list[object] = []

    async def batches() -> None:
        started.append("batches")

    async def examples(sandbox: object, parallel: int) -> None:
        started.append(("examples", parallel))

    asked: list[bool] = []

    def sandboxes(settings: object, worker: bool = False) -> object:
        asked.append(worker)
        return object()

    with (
        mock.patch.object(worker, "_loop", batches),
        mock.patch.object(worker, "_examples_loop", examples),
        mock.patch.object(worker, "get_sandbox", sandboxes),
    ):
        asyncio.run(worker._main())
    assert started == ["batches", ("examples", get_settings().examples_parallel)]
    # the batches' instance: the gate in front of Jobe is shared, not a second one
    assert asked == [True]
    assert get_settings().examples_parallel == 2  # the default: a weak server


def test_draft_task_is_not_judged_or_graded(session: Session) -> None:
    practice, group = _practice(session, (2.0, 3.0))
    t1, t2 = practice.tasks
    t2.draft = True
    a = _student(session, group, 1)
    _submit(session, a, t1, "OK OK")
    draft_sub = _submit(session, a, t2, "OK OK")
    sandbox = FakeSandbox()

    _run(session, sandbox, practice, group)

    assert sandbox.calls == 1
    grade = _grade(session, a, practice)
    assert grade.task_scores == {str(t1.id): 2.0}
    assert grade.prelim_comment == "Засчитаны все задачи."  # the draft is not named
    assert draft_sub.status == "uploaded"
