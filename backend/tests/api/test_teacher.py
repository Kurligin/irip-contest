from collections.abc import Iterator
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest import mock

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.api import teacher
from app.config import get_settings
from app.db import get_session
from app.judging.testgen import REFERENCE_OUTPUT_MAX
from app.llm import LLMUnavailable
from app.models import (
    AiSolution,
    Analysis,
    BatchRun,
    Course,
    CourseStudent,
    CourseTeacher,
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
from app.moodle_ws import MoodleError
from app.sandbox.base import RunResult
from app.sandbox.langs import VARIANTS
from tests.test_testgen import FULL, FakeLLM, FakeSandbox, items, ok, tle

REF = "print(sum(map(int, input().split())))"


@dataclass
class World:
    teacher: User
    stranger: User  # teaches another course
    student: User
    other: User
    absent: User  # in the group, never submitted
    group: Group
    practice: Practice
    task: Task
    sub: Submission  # the student's submission
    other_sub: Submission


class Holder:
    llm: Any = FakeLLM()
    sandbox: Any = FakeSandbox({})


@pytest.fixture
def fakes() -> type[Holder]:
    Holder.llm = FakeLLM()
    Holder.sandbox = FakeSandbox({})
    return Holder


@pytest.fixture
def client(session: Session, fakes: type[Holder]) -> Iterator[TestClient]:
    probe = FastAPI()
    probe.add_middleware(SessionMiddleware, secret_key=get_settings().secret_key)
    probe.include_router(teacher.router)
    probe.dependency_overrides[get_session] = lambda: session
    probe.dependency_overrides[teacher.llm_dep] = lambda: fakes.llm
    probe.dependency_overrides[teacher.sandbox_dep] = lambda: fakes.sandbox

    @probe.get("/test-login/{user_id}")
    def login(user_id: int, request: Request) -> None:
        request.session["user_id"] = user_id

    # background jobs open their own session: give them the test one
    with (
        mock.patch.object(teacher, "SessionLocal", lambda: nullcontext(session)),
        mock.patch.object(teacher, "access_token", return_value="tok"),
    ):
        yield TestClient(probe)


@pytest.fixture
def world(session: Session) -> World:
    course = Course(lti_context_id="c1", title="Алгоритмы")
    foreign = Course(lti_context_id="c2", title="Другой курс")
    group = Group(course=course, moodle_group_id=1, name="БСБО-01-24")
    practice = Practice(
        course=course,
        lti_resource_link_id="r1",
        title="Практика 1",
        lineitem_url="https://moodle/lineitem",
    )
    task = Task(
        practice=practice,
        position=1,
        title="Сумма",
        statement_md="Сложите два числа",
        examples=[{"input": "1 2\n", "output": "3\n"}],
        max_score=5.0,
        reference_lang="python",
        reference_source=REF,
    )
    task.tests = [
        TestCase(position=1, kind="example", label="пример", input="1 2\n"),
        TestCase(
            position=2,
            kind="edge",
            label="ноль",
            input="0 0\n",
            valid=False,
            invalid_reason="эталон: TLE",
        ),
        TestCase(position=3, kind="custom", label="свой", input="2 2\n", expected="4"),
    ]
    task.tests[0].expected = "3"
    users = [
        User(lti_sub=s, name=n)
        for s, n in [
            ("t", "Препод"),
            ("x", "Чужой препод"),
            ("s", "Орлова"),
            ("o", "Петров"),
            ("a", "Яковлев"),
        ]
    ]
    session.add_all([course, foreign, group, practice, *users])
    session.flush()
    t, x, s, o, a = users
    session.add_all(
        [
            CourseTeacher(user_id=t.id, course_id=course.id),
            CourseTeacher(user_id=x.id, course_id=foreign.id),
            CourseStudent(user_id=s.id, course_id=course.id),
            *(Membership(user_id=u.id, group_id=group.id) for u in (s, o, a)),
        ]
    )
    now = datetime.now(UTC)
    sub = Submission(user_id=s.id, task_id=task.id, lang="python", source="a")
    other_sub = Submission(user_id=o.id, task_id=task.id, lang="python", source="b")
    sub.created_at = other_sub.created_at = now - timedelta(hours=1)
    session.add_all([sub, other_sub])
    session.flush()
    session.add_all(
        [
            TestRun(submission_id=sub.id, test_id=task.tests[0].id, verdict="OK"),
            TestRun(
                submission_id=sub.id,
                test_id=task.tests[2].id,
                verdict="WA",
                time_ms=12,
                memory_kb=3000,
            ),
            TestRun(submission_id=other_sub.id, test_id=task.tests[0].id, verdict="OK"),
            TestRun(submission_id=other_sub.id, test_id=task.tests[2].id, verdict="OK"),
        ]
    )
    sub.status = other_sub.status = "judged"
    session.commit()
    return World(t, x, s, o, a, group, practice, task, sub, other_sub)


def login(client: TestClient, user: User) -> None:
    client.get(f"/test-login/{user.id}")


def add_grade(session: Session, user: User, practice: Practice, **kw: Any) -> Grade:
    grade = Grade(user_id=user.id, practice_id=practice.id, **kw)
    session.add(grade)
    session.commit()
    return grade


def endpoints(w: World) -> list[tuple[str, str]]:
    p, g, t = w.practice.id, w.group.id, w.task.id
    return [
        ("GET", f"/api/teacher/practices/{p}"),
        ("PUT", f"/api/teacher/practices/{p}"),
        ("POST", f"/api/teacher/practices/{p}/tasks"),
        ("PUT", f"/api/teacher/tasks/{t}"),
        ("DELETE", f"/api/teacher/tasks/{t}"),
        ("GET", f"/api/teacher/tasks/{t}/tests"),
        ("GET", f"/api/teacher/tests/{w.task.tests[0].id}"),
        ("PUT", f"/api/teacher/tasks/{t}/tests"),
        ("POST", f"/api/teacher/tests/{w.task.tests[2].id}/keep"),
        ("POST", f"/api/teacher/tests/{w.task.tests[2].id}/take-reference"),
        ("POST", f"/api/teacher/tasks/{t}/tests/generate"),
        ("POST", f"/api/teacher/tasks/{t}/reference/generate"),
        ("PUT", f"/api/teacher/tasks/{t}/reference"),
        ("GET", f"/api/teacher/practices/{p}/groups"),
        ("PUT", f"/api/teacher/practices/{p}/groups"),
        ("POST", f"/api/teacher/practices/{p}/groups/sync"),
        ("POST", f"/api/teacher/practices/{p}/groups/{g}/run"),
        ("GET", f"/api/teacher/practices/{p}/runs"),
        ("GET", f"/api/teacher/practices/{p}/groups/{g}/report"),
        ("GET", f"/api/teacher/submissions/{w.other_sub.id}"),
        ("GET", f"/api/teacher/submissions/{w.other_sub.id}/runs/{w.task.tests[0].id}"),
        ("PUT", f"/api/teacher/grades/{w.student.id}/{p}"),
        ("POST", f"/api/teacher/practices/{p}/groups/{g}/publish"),
    ]


def test_student_gets_403_on_teacher_api(client: TestClient, world: World) -> None:
    login(client, world.student)
    with mock.patch.object(teacher, "publish_score") as publish:
        for method, url in endpoints(world):
            assert client.request(method, url, json={}).status_code == 403, url
    publish.assert_not_called()


def test_teacher_of_other_course_gets_403(client: TestClient, world: World) -> None:
    login(client, world.stranger)
    for method, url in endpoints(world):
        assert client.request(method, url, json={}).status_code == 403, url


def test_anonymous_gets_401(client: TestClient, world: World) -> None:
    url = f"/api/teacher/practices/{world.practice.id}"
    assert client.get(url).status_code == 401


def test_practice_and_tasks_crud(
    client: TestClient, world: World, session: Session
) -> None:
    login(client, world.teacher)
    p = world.practice.id
    r = client.put(f"/api/teacher/practices/{p}", json={"title": "Новая"})
    assert r.status_code == 200 and r.json()["title"] == "Новая"
    r = client.post(
        f"/api/teacher/practices/{p}/tasks", json={"title": "Вторая", "max_score": 3}
    )
    assert r.status_code == 201
    new_id = r.json()["id"]
    tasks = client.get(f"/api/teacher/practices/{p}").json()["tasks"]
    assert [(t["title"], t["position"]) for t in tasks] == [
        ("Сумма", 1),
        ("Вторая", 2),
    ]
    assert client.delete(f"/api/teacher/tasks/{new_id}").status_code == 204
    assert session.get(Task, new_id) is None


def test_delete_task_with_submissions_is_refused(
    client: TestClient, world: World, session: Session
) -> None:
    login(client, world.teacher)
    assert client.delete(f"/api/teacher/tasks/{world.task.id}").status_code == 409
    assert session.get(Task, world.task.id) is not None


def task_body(**kw: Any) -> dict[str, Any]:
    return {"title": "Сумма", "max_score": 5, **kw}


def test_task_limits_over_sandbox_maximum_are_422(
    client: TestClient, world: World
) -> None:
    login(client, world.teacher)
    url = f"/api/teacher/tasks/{world.task.id}"
    assert client.put(url, json=task_body(time_limit_ms=16_000)).status_code == 422
    assert client.put(url, json=task_body(memory_mb=501)).status_code == 422
    assert client.put(url, json=task_body(time_limit_ms=0)).status_code == 422


def test_task_over_the_current_sandbox_is_422(
    client: TestClient, world: World, fakes: type[Holder]
) -> None:
    # Jobe: 256 MB at most and no Rust; a sandbox without C++ 23
    login(client, world.teacher)
    url = f"/api/teacher/tasks/{world.task.id}"
    fakes.sandbox.max_memory_mb = 256
    fakes.sandbox.runs = ["python312", "cpp17"]
    assert client.put(url, json=task_body(memory_mb=256)).status_code == 200
    r = client.put(url, json=task_body(memory_mb=257))
    assert r.status_code == 422
    assert "256 МБ" in r.json()["detail"]
    r = client.put(url, json=task_body(languages=["python312", "cpp23"]))
    assert r.status_code == 422
    assert "C++23" in r.json()["detail"]
    new = f"/api/teacher/practices/{world.practice.id}/tasks"
    assert client.post(new, json=task_body(languages=["rust"])).status_code == 422
    assert client.post(new, json=task_body(memory_mb=300)).status_code == 422
    # Jobe: 10 s at most, a run holds one of its users up to 3x that
    fakes.sandbox.max_time_ms = 10_000
    assert client.put(url, json=task_body(time_limit_ms=10_000)).status_code == 200
    r = client.put(url, json=task_body(time_limit_ms=10_001))
    assert r.status_code == 422
    assert r.json()["detail"] == "Время — не больше 10 с: это предел песочницы"
    assert client.post(new, json=task_body()).status_code == 201


def test_reference_in_a_language_the_sandbox_lacks_is_422(
    client: TestClient, world: World, fakes: type[Holder]
) -> None:
    login(client, world.teacher)
    fakes.sandbox.runs = ["python312", "cpp17"]  # a sandbox without Go
    url = f"/api/teacher/tasks/{world.task.id}/reference"
    r = client.put(url, json={"lang": "go", "source": "package main"})
    assert r.status_code == 422
    assert "Go" in r.json()["detail"]
    # Rust runs nowhere: not a reference language at all
    r = client.put(url, json={"lang": "rust", "source": "fn main() {}"})
    assert r.status_code == 422


def test_task_languages_are_variants(
    client: TestClient, world: World, session: Session
) -> None:
    login(client, world.teacher)
    url = f"/api/teacher/tasks/{world.task.id}"
    r = client.put(url, json=task_body(languages=["cpp", "cpp20", "cpp17"]))
    assert r.status_code == 200
    assert r.json()["languages"] == ["cpp17", "cpp20"]  # old "cpp" is C++ 17
    assert client.put(url, json=task_body(languages=["cpp99"])).status_code == 422
    world.task.languages = ["python", "cpp"]  # stored before the variants
    session.commit()
    tasks = client.get(f"/api/teacher/practices/{world.practice.id}").json()["tasks"]
    assert tasks[0]["languages"] == ["python312", "cpp17"]


def test_limit_change_invalidates_runs(
    client: TestClient, world: World, session: Session
) -> None:
    login(client, world.teacher)
    url = f"/api/teacher/tasks/{world.task.id}"
    assert client.put(url, json=task_body(statement_md="другой")).status_code == 200
    session.refresh(world.sub)
    assert world.sub.status == "judged"  # statement edit keeps verdicts

    assert client.put(url, json=task_body(time_limit_ms=2000)).status_code == 200
    session.refresh(world.sub)
    assert world.sub.status == "uploaded" and world.sub.runs == []


def test_put_tests_replaces_and_invalidates(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    url = f"/api/teacher/tasks/{world.task.id}/tests"
    body = [
        {"label": "пример", "kind": "example", "input": "1 2\n", "expected": "3"},
        {"label": "мой", "kind": "custom", "input": "5 5\n", "expected": "10"},
    ]
    r = client.put(url, json=body)
    assert r.status_code == 200
    assert [(t["label"], t["expected"]) for t in client.get(url).json()] == [
        ("пример", "3"),
        ("мой", "10"),
    ]
    session.refresh(world.sub)
    assert world.sub.status == "uploaded" and world.sub.runs == []


def test_put_reference_invalidates_and_refills_generated(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    login(client, world.teacher)
    # a flag left from the old reference on a generated test
    world.task.tests[1].reference_output = "old\n"
    session.commit()
    new = "print(-1)"
    fakes.sandbox = FakeSandbox(
        {new: {"0 0\n": ok("-1\n"), "1 2\n": ok("-1\n"), "2 2\n": ok("-1\n")}}
    )
    r = client.put(
        f"/api/teacher/tasks/{world.task.id}/reference",
        json={"lang": "python", "source": new},
    )
    assert r.status_code == 200
    session.refresh(world.task)
    assert world.task.reference_source == new
    example, edge, custom = world.task.tests
    session.refresh(edge)
    session.refresh(example)
    assert (edge.expected, edge.valid) == ("-1\n", True)
    # the answer is the new reference's: no old output to offer next to it
    assert (edge.reference_output, edge.ref_checked) == (None, True)
    assert len(fakes.sandbox.calls) == 1  # one run for all the tests
    # the example keeps the statement answer and the new reference fails it
    assert (example.expected, example.valid) == ("3", False)
    # a custom test keeps the teacher's answer; the new reference disagrees with it
    session.refresh(custom)
    assert (custom.expected, custom.valid) == ("4", False)
    assert custom.reference_output == "-1\n"
    session.refresh(world.sub)
    assert world.sub.status == "uploaded"


def ref_sandbox() -> FakeSandbox:
    inputs = [f"{i} {i}\n" for i in range(len(FULL))]  # killer: "0 0"
    outputs = {s: ok(f"{sum(map(int, s.split()))}\n") for s in [*inputs, "1 2\n"]}
    return FakeSandbox({REF: outputs})


def test_generate_tests_fills_expected_and_ai_solutions(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    login(client, world.teacher)
    fakes.llm = FakeLLM(json_answers=(items(*FULL),))
    fakes.sandbox = ref_sandbox()
    r = client.post(f"/api/teacher/tasks/{world.task.id}/tests/generate")
    assert r.status_code == 200
    tests = r.json()
    kinds = [t["kind"] for t in tests]
    # the old generated edge test is replaced, example and custom are kept
    assert kinds == ["example", "custom", *FULL]
    assert tests[2]["expected"] == "0\n" and tests[2]["valid"]
    session.refresh(world.sub)
    assert world.sub.status == "uploaded"
    solutions = session.scalars(
        select(AiSolution).where(AiSolution.task_id == world.task.id)
    ).all()
    assert len(solutions) == 6


class DownLLM(FakeLLM):
    async def complete_json(self, system: str, user: str, schema: dict) -> dict:
        raise LLMUnavailable("502")

    async def complete_code(self, system: str, user: str, lang: str) -> str:
        raise LLMUnavailable("502")


def internal() -> RunResult:
    return RunResult("internal", "", "", "", None, None, 0)


@pytest.mark.parametrize("what", ["tests", "reference"])
def test_generate_llm_unavailable_is_503(
    client: TestClient, world: World, fakes: type[Holder], what: str
) -> None:
    login(client, world.teacher)
    fakes.llm = DownLLM()
    r = client.post(f"/api/teacher/tasks/{world.task.id}/{what}/generate")
    assert r.status_code == 503
    assert "Нейросеть" in r.json()["detail"]


def test_generate_tests_sandbox_unavailable_is_503(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    login(client, world.teacher)
    fakes.llm = FakeLLM(json_answers=(items(*FULL),))
    inputs = [f"{i} {i}\n" for i in range(len(FULL))]  # killer: "0 0"
    fakes.sandbox = FakeSandbox({REF: {s: internal() for s in [*inputs, "1 2\n"]}})
    r = client.post(f"/api/teacher/tasks/{world.task.id}/tests/generate")
    assert r.status_code == 503
    assert "есочниц" in r.json()["detail"]
    session.refresh(world.task)
    assert len(world.task.tests) == 3  # nothing changed


def test_generate_reference(
    client: TestClient, world: World, fakes: type[Holder]
) -> None:
    login(client, world.teacher)
    fakes.llm = FakeLLM(code_answers=(REF,))
    fakes.sandbox = ref_sandbox()
    r = client.post(f"/api/teacher/tasks/{world.task.id}/reference/generate")
    assert r.status_code == 200
    assert r.json() == {"lang": "python", "source": REF, "example_outputs": ["3\n"]}


def test_generate_reference_runs_task_variant(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    login(client, world.teacher)
    world.task.languages = ["cpp20"]
    session.commit()
    fakes.llm = FakeLLM(code_answers=(REF,))
    fakes.sandbox = ref_sandbox()
    url = f"/api/teacher/tasks/{world.task.id}/reference/generate?lang=cpp"
    r = client.post(url)
    assert r.status_code == 200
    assert r.json()["lang"] == "cpp"  # stored as the base language, run as the variant
    assert {c[0] for c in fakes.sandbox.calls} == {"cpp20"}


def test_group_settings_save_plans_nightly(
    client: TestClient, world: World, session: Session
) -> None:
    login(client, world.teacher)
    url = f"/api/teacher/practices/{world.practice.id}/groups"
    default = client.get(url).json()
    assert default == [
        {
            "group_id": world.group.id,
            "name": "БСБО-01-24",
            "deadline": None,
            "strictness": "normal",
            "run_hour": 3,
            "students": 3,
            "submitted": 2,
        }
    ]
    deadline = datetime(2026, 12, 1, 18, 0, tzinfo=UTC)
    body = [{"group_id": world.group.id, "deadline": deadline.isoformat()}]
    assert client.put(url, json=body).status_code == 200
    gs = session.get(GroupSettings, (world.practice.id, world.group.id))
    assert gs is not None and gs.deadline == deadline
    night = session.scalars(select(BatchRun).where(BatchRun.nightly)).one()
    assert night.scheduled_at > deadline

    body = [{"group_id": world.group.id, "deadline": None}]
    assert client.put(url, json=body).status_code == 200
    assert session.scalars(select(BatchRun)).all() == []


def test_group_counts_match_report(
    client: TestClient, world: World, session: Session
) -> None:
    """students and submitted are the report's rows and rows with a submission;
    a second submission of the same student is not counted twice."""
    session.add(
        Submission(
            user_id=world.student.id, task_id=world.task.id, lang="cpp20", source=""
        )
    )
    session.commit()
    login(client, world.teacher)
    p, g = world.practice.id, world.group.id
    [row] = client.get(f"/api/teacher/practices/{p}/groups").json()
    rows = client.get(f"/api/teacher/practices/{p}/groups/{g}/report").json()["rows"]
    sent = [r for r in rows if any(t["submission_id"] for t in r["tasks"])]
    assert (row["students"], row["submitted"]) == (len(rows), len(sent)) == (3, 2)


def test_group_of_other_course_is_404(
    client: TestClient, world: World, session: Session
) -> None:
    foreign = session.scalars(select(Course).where(Course.lti_context_id == "c2")).one()
    g = Group(course_id=foreign.id, name="чужая")
    session.add(g)
    session.commit()
    login(client, world.teacher)
    p = world.practice.id
    assert (
        client.post(f"/api/teacher/practices/{p}/groups/{g.id}/run").status_code == 404
    )
    r = client.put(f"/api/teacher/practices/{p}/groups", json=[{"group_id": g.id}])
    assert r.status_code == 404


def test_run_now_and_runs_list(client: TestClient, world: World) -> None:
    login(client, world.teacher)
    p, g = world.practice.id, world.group.id
    r = client.post(f"/api/teacher/practices/{p}/groups/{g}/run")
    assert r.status_code == 201 and r.json()["status"] == "queued"
    runs = client.get(f"/api/teacher/practices/{p}/runs").json()
    assert [x["id"] for x in runs] == [r.json()["id"]]


def test_sync_groups(client: TestClient, world: World) -> None:
    login(client, world.teacher)
    with mock.patch.object(teacher, "sync_groups", return_value=2) as sync:
        r = client.post(f"/api/teacher/practices/{world.practice.id}/groups/sync")
    assert r.status_code == 200 and r.json() == {"groups": 2}
    assert sync.call_args.args[1].lti_context_id == "c1"


def test_report_filter_flagged(
    client: TestClient, world: World, session: Session
) -> None:
    session.add(Analysis(submission_id=world.sub.id, ai_level="strong"))
    session.add(Analysis(submission_id=world.other_sub.id))
    add_grade(
        session,
        world.student,
        world.practice,
        prelim_score=2.5,
        task_scores={str(world.task.id): 2.5},
    )
    login(client, world.teacher)
    url = f"/api/teacher/practices/{world.practice.id}/groups/{world.group.id}/report"
    full = client.get(url).json()
    assert [r["user"]["name"] for r in full["rows"]] == ["Орлова", "Петров", "Яковлев"]
    assert full["summary"] == {"works": 2, "flagged": 1}
    row = full["rows"][0]
    assert row["prelim_score"] == 2.5
    assert row["tasks"][0]["submitted_at"] is not None
    assert row["tasks"][0] | {"findings": None, "submitted_at": None} == {
        "task_id": world.task.id,
        "submission_id": world.sub.id,
        "passed": 1,
        "total": 2,
        "failed_labels": ["свой"],
        "score": 2.5,
        "manual_score": None,
        "late": False,
        "ai_level": "strong",
        "findings": None,
        "similar_to": [],
        "only_examples": False,
        "reasons": [],
        "supported": True,
        "submitted_at": None,
        "style": None,
    }
    absent = full["rows"][2]["tasks"][0]
    assert absent["submission_id"] is None and absent["total"] == 0
    assert absent["submitted_at"] is None

    flagged = client.get(url, params={"flagged": "true"}).json()
    assert [r["user"]["name"] for r in flagged["rows"]] == ["Орлова"]
    assert flagged["summary"] == full["summary"]


def test_report_marks_only_examples(
    client: TestClient, world: World, session: Session
) -> None:
    # printing the answers passes the examples and fails every hidden test
    hidden = [
        TestCase(task_id=world.task.id, position=p, kind="edge", label=f"t{p}")
        for p in (4, 5, 6)
    ]
    session.add_all(hidden)
    session.flush()
    session.add_all(
        TestRun(submission_id=world.sub.id, test_id=t.id, verdict="WA") for t in hidden
    )
    session.commit()
    login(client, world.teacher)
    url = f"/api/teacher/practices/{world.practice.id}/groups/{world.group.id}/report"
    report = client.get(url).json()
    tasks = {r["user"]["name"]: r["tasks"][0] for r in report["rows"]}
    assert tasks["Орлова"]["only_examples"] is True
    assert tasks["Петров"]["only_examples"] is False
    assert report["summary"] == {"works": 2, "flagged": 1}


def test_report_gives_reasons_as_a_list_and_support(
    client: TestClient, world: World, session: Session
) -> None:
    # a list, so the screen does not cut "Стиль: докстринги, аннотации типов" at commas
    reasons = [{"text": "Стиль: докстринги, аннотации типов"}]
    session.add(Analysis(submission_id=world.sub.id, ai_level="none", reasons=reasons))
    session.add(Analysis(submission_id=world.other_sub.id, supported=False))
    session.commit()
    login(client, world.teacher)
    url = f"/api/teacher/practices/{world.practice.id}/groups/{world.group.id}/report"
    tasks = {r["user"]["name"]: r["tasks"][0] for r in client.get(url).json()["rows"]}
    assert tasks["Орлова"]["reasons"] == reasons
    assert tasks["Орлова"]["supported"] is True
    assert tasks["Петров"]["supported"] is False
    assert tasks["Яковлев"]["supported"] is None  # nothing sent, nothing analysed
    detail = client.get(f"/api/teacher/submissions/{world.other_sub.id}").json()
    assert detail["supported"] is False


def test_change_of_style_is_given_and_is_a_flag(
    client: TestClient, world: World, session: Session
) -> None:
    style = {
        "state": "changed",
        "works": 4,
        "reasons": [{"title": "Имена", "usual": "короткие", "now": "длинные"}],
    }
    session.add(Analysis(submission_id=world.sub.id, style=style))
    session.commit()
    login(client, world.teacher)
    url = f"/api/teacher/practices/{world.practice.id}/groups/{world.group.id}/report"
    report = client.get(url).json()
    tasks = {r["user"]["name"]: r["tasks"][0] for r in report["rows"]}
    assert tasks["Орлова"]["style"] == style
    assert tasks["Петров"]["style"] is None
    assert report["summary"] == {"works": 2, "flagged": 1}
    detail = client.get(f"/api/teacher/submissions/{world.sub.id}").json()
    assert detail["style"] == style


def test_submission_detail(client: TestClient, world: World) -> None:
    login(client, world.teacher)
    r = client.get(f"/api/teacher/submissions/{world.sub.id}")
    assert r.status_code == 200
    data = r.json()
    assert data["source"] == "a" and data["user"]["name"] == "Орлова"
    assert data["lang_name"] == "Python 3.12.3"
    tests = data["tests"]
    assert [(t["label"], t["verdict"]) for t in tests] == [
        ("пример", "OK"),
        ("ноль", None),
        ("свой", "WA"),
    ]
    assert tests[1]["invalid_reason"] == "эталон: TLE" and not tests[1]["valid"]
    assert (tests[2]["time_ms"], tests[2]["memory_kb"]) == (12, 3000)
    assert data["findings"] == [] and data["ai_level"] is None


def test_put_grade_creates_and_updates(
    client: TestClient, world: World, session: Session
) -> None:
    login(client, world.teacher)
    url = f"/api/teacher/grades/{world.absent.id}/{world.practice.id}"
    body = {"final_score": 4, "final_comment": "очно", "locked_in_person": True}
    assert client.put(url, json=body).status_code == 200
    grade = session.scalars(select(Grade).where(Grade.user_id == world.absent.id)).one()
    assert (grade.final_score, grade.locked_in_person) == (4, True)
    assert client.put(url, json={"final_score": -1}).status_code == 422


def publish(client: TestClient, world: World) -> Any:
    url = f"/api/teacher/practices/{world.practice.id}/groups/{world.group.id}/publish"
    return client.post(url)


def test_publish_skips_locked(
    client: TestClient, world: World, session: Session
) -> None:
    add_grade(session, world.student, world.practice, prelim_score=3.0)
    locked = add_grade(
        session, world.other, world.practice, prelim_score=4.0, locked_in_person=True
    )
    login(client, world.teacher)
    with mock.patch.object(teacher, "publish_score") as sent:
        r = publish(client, world)
    assert r.status_code == 200
    assert r.json() == {
        "sent": 1,
        "unchanged": 0,
        "skipped_locked": 1,
        "skipped_overridden": 0,
        "failed": 0,
        "unchecked": 1,  # no web service here: sent, but overrides are unknown
    }
    assert [c.args[1].id for c in sent.call_args_list] == [world.student.id]
    session.refresh(locked)
    assert locked.published_at is None


def test_publish_sends_final_over_prelim(
    client: TestClient, world: World, session: Session
) -> None:
    grade = add_grade(
        session,
        world.student,
        world.practice,
        prelim_score=3.0,
        prelim_comment="черновик",
        final_score=4.5,
        final_comment="итог",
    )
    prelim_only = add_grade(
        session, world.other, world.practice, prelim_score=2.0, prelim_comment="ок"
    )
    add_grade(session, world.absent, world.practice)  # no score: not sent
    login(client, world.teacher)
    with mock.patch.object(teacher, "publish_score") as sent:
        r = publish(client, world)
    assert r.json()["sent"] == 2
    calls = {c.args[1].id: c.args[2:] for c in sent.call_args_list}
    assert calls == {
        world.student.id: (4.5, 5.0, "итог"),
        world.other.id: (2.0, 5.0, "ок"),
    }
    session.refresh(grade)
    session.refresh(prelim_only)
    assert grade.published_score == 4.5 and grade.published_at is not None
    assert prelim_only.published_comment == "ок"
    assert grade.published_details[str(world.task.id)]["submission_id"] == world.sub.id


def test_publish_failure_keeps_snapshot_unchanged(
    client: TestClient, world: World, session: Session
) -> None:
    grade = add_grade(session, world.student, world.practice, prelim_score=3.0)
    login(client, world.teacher)
    with mock.patch.object(teacher, "publish_score", side_effect=ValueError("no")):
        r = publish(client, world)
    assert r.json()["failed"] == 1 and r.json()["sent"] == 0
    session.refresh(grade)
    assert grade.published_at is None


def journal(session: Session, *entries: tuple[User, dict[str, Any]]) -> Any:
    """What Moodle's gradebook holds for these students."""
    for n, (user, _) in enumerate(entries, start=70):
        user.moodle_user_id = n
    session.commit()
    items = {
        u.moodle_user_id: {"gradeisoverridden": False, "grademax": 10.0, **entry}
        for u, entry in entries
    }
    return mock.patch.object(teacher, "journal_grades", return_value=items)


def test_publish_skips_grades_overridden_in_moodle(
    client: TestClient, world: World, session: Session
) -> None:
    add_grade(session, world.student, world.practice, prelim_score=3.0)
    manual = add_grade(session, world.other, world.practice, prelim_score=4.0)
    add_grade(session, world.absent, world.practice)  # no score: nothing to skip
    login(client, world.teacher)
    with (
        journal(
            session,
            (world.student, {"graderaw": None, "feedback": ""}),
            (world.other, {"graderaw": 9.0, "gradeisoverridden": True}),
            (world.absent, {"graderaw": 9.0, "gradeisoverridden": True}),
        ),
        mock.patch.object(teacher, "publish_score") as sent,
    ):
        body = publish(client, world).json()
    assert body == {
        "sent": 1,
        "unchanged": 0,
        "skipped_locked": 0,
        "skipped_overridden": 1,
        "failed": 0,
        "unchecked": 0,
    }
    assert [c.args[1].id for c in sent.call_args_list] == [world.student.id]
    session.refresh(manual)
    assert manual.published_at is None


def test_second_publish_does_not_resend_what_the_journal_has(
    client: TestClient, world: World, session: Session
) -> None:
    # 3.5 of 5 is 7 of 10 in the journal
    same = add_grade(
        session, world.student, world.practice, prelim_score=3.5, prelim_comment="ок"
    )
    add_grade(
        session, world.other, world.practice, prelim_score=3.5, prelim_comment="ок"
    )
    add_grade(session, world.absent, world.practice, prelim_score=3.49)
    login(client, world.teacher)
    with (
        journal(
            session,
            (world.student, {"graderaw": 7.0, "feedback": "ок"}),
            (world.other, {"graderaw": 7.0, "feedback": "старый отзыв"}),
            (world.absent, {"graderaw": 7.0, "feedback": ""}),
        ),
        mock.patch.object(teacher, "publish_score") as sent,
    ):
        body = publish(client, world).json()
    assert (body["sent"], body["unchanged"]) == (2, 1)
    assert [c.args[1].id for c in sent.call_args_list] == [
        world.other.id,
        world.absent.id,
    ]
    session.refresh(same)
    assert same.published_score == 3.5  # the student still gets the fresh snapshot


def test_publish_without_an_answer_about_overrides_still_sends(
    client: TestClient, world: World, session: Session
) -> None:
    # Moodle itself keeps an overridden grade, only the count is lost
    grade = add_grade(session, world.student, world.practice, prelim_score=3.0)
    login(client, world.teacher)
    with (
        mock.patch.object(teacher, "journal_grades", side_effect=MoodleError("no")),
        mock.patch.object(teacher, "publish_score"),
    ):
        body = publish(client, world).json()
    assert (body["sent"], body["unchecked"]) == (1, 1)
    session.refresh(grade)
    assert grade.published_score == 3.0


# --- regressions of the review ----------------------------------------------


def busy(session: Session) -> bool:
    """A transaction is open or the session holds unsaved changes."""
    return session.in_transaction() or bool(
        session.dirty or session.new or session.deleted
    )


class SpyLLM(FakeLLM):
    def __init__(self, session: Session, *a: Any, **kw: Any) -> None:
        super().__init__(*a, **kw)
        self.session = session
        self.busy: list[bool] = []

    async def complete_json(self, system: str, user: str, schema: dict) -> dict:
        self.busy.append(busy(self.session))
        return await super().complete_json(system, user, schema)

    async def complete_code(self, system: str, user: str, lang: str) -> str:
        self.busy.append(busy(self.session))
        return await super().complete_code(system, user, lang)


class SpySandbox(FakeSandbox):
    def __init__(self, session: Session, programs: dict[str, Any]) -> None:
        super().__init__(programs)
        self.session = session
        self.busy: list[bool] = []

    async def run_many(
        self, lang: str, source: str, stdins: list[str], limits: Any
    ) -> list[RunResult]:
        self.busy.append(busy(self.session))
        return await super().run_many(lang, source, stdins, limits)


def test_no_open_transaction_while_model_and_sandbox_work(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    login(client, world.teacher)
    t = world.task.id
    fakes.llm = SpyLLM(session, json_answers=(items(*FULL),))
    fakes.sandbox = SpySandbox(session, ref_sandbox().programs)
    assert client.post(f"/api/teacher/tasks/{t}/tests/generate").status_code == 200
    # tests, then 6 AI solutions in the background; killer generator, reference
    assert fakes.llm.busy == [False] * 7 and fakes.sandbox.busy == [False] * 2

    fakes.llm = SpyLLM(session, code_answers=(REF,))
    assert client.post(f"/api/teacher/tasks/{t}/reference/generate").status_code == 200
    assert fakes.llm.busy == [False] and fakes.sandbox.busy == [False] * 4

    r = client.put(
        f"/api/teacher/tasks/{t}/reference", json={"lang": "python", "source": REF}
    )
    # generated tests, examples and the custom tests' answers: one batch
    assert r.status_code == 200 and fakes.sandbox.busy == [False] * 5


def test_task_changed_while_reference_runs_is_409(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    class Racing(FakeSandbox):
        async def run_many(self, *a: Any) -> list[RunResult]:
            # another teacher changes the limits meanwhile
            session.execute(
                update(Task).where(Task.id == world.task.id).values(memory_mb=64)
            )
            session.commit()
            return await super().run_many(*a)

    login(client, world.teacher)
    fakes.sandbox = Racing(
        {"print(1)": {"1 2\n": ok("1\n"), "0 0\n": ok("1\n"), "2 2\n": ok("1\n")}}
    )
    r = client.put(
        f"/api/teacher/tasks/{world.task.id}/reference",
        json={"lang": "python", "source": "print(1)"},
    )
    assert r.status_code == 409
    session.refresh(world.task)
    assert world.task.reference_source == REF


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("PUT", "", task_body(time_limit_ms=2000)),
        ("PUT", "/tests", []),
        ("POST", "/tests/generate", None),
        ("PUT", "/reference", {"lang": "python", "source": REF}),
    ],
)
def test_task_edits_during_running_batch_are_409(
    client: TestClient,
    world: World,
    session: Session,
    fakes: type[Holder],
    method: str,
    path: str,
    body: Any,
) -> None:
    session.add(
        BatchRun(
            practice_id=world.practice.id,
            group_id=world.group.id,
            scheduled_at=datetime.now(UTC),
            status="running",
        )
    )
    session.commit()
    login(client, world.teacher)
    url = f"/api/teacher/tasks/{world.task.id}{path}"
    r = client.request(method, url, json=body)
    assert r.status_code == 409
    assert r.json()["detail"] == "Идёт проверка, попробуйте после её окончания"
    assert fakes.llm.prompts == [] and fakes.sandbox.calls == []
    session.refresh(world.sub)
    assert world.sub.status == "judged"
    # the statement is not a test: it can be edited during a run
    r = client.put(f"/api/teacher/tasks/{world.task.id}", json=task_body(title="Иное"))
    assert r.status_code == 200


def test_saving_groups_plans_past_deadline_at_night_once(
    client: TestClient, world: World, session: Session
) -> None:
    login(client, world.teacher)
    url = f"/api/teacher/practices/{world.practice.id}/groups"
    past = (datetime.now(UTC) - timedelta(days=10)).isoformat()
    body = [{"group_id": world.group.id, "deadline": past, "run_hour": 3}]
    assert client.put(url, json=body).status_code == 200
    run = session.scalars(select(BatchRun)).one()
    # not right now: the nearest 03:00 from now
    assert datetime.now(UTC) < run.scheduled_at < datetime.now(UTC) + timedelta(days=1)
    run.status = "done"
    session.commit()

    body[0]["strictness"] = "strict"  # deadline and hour unchanged
    assert client.put(url, json=body).status_code == 200
    assert len(session.scalars(select(BatchRun)).all()) == 1


class JunkLLM(FakeLLM):
    async def complete_json(self, system: str, user: str, schema: dict) -> dict:
        raise ValueError("not json")


def test_generate_tests_empty_answer_keeps_old_tests(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    login(client, world.teacher)
    fakes.llm = JunkLLM()
    r = client.post(f"/api/teacher/tasks/{world.task.id}/tests/generate")
    assert r.status_code == 503
    assert r.json()["detail"] == "Нейросеть не вернула тесты, попробуйте ещё раз"
    session.expire_all()
    assert [t.kind for t in world.task.tests] == ["example", "edge", "custom"]
    assert world.sub.status == "judged"


def test_generate_reference_sandbox_down_is_503_after_one_call(
    client: TestClient, world: World, fakes: type[Holder]
) -> None:
    login(client, world.teacher)
    fakes.llm = FakeLLM(code_answers=(REF, REF, REF))
    fakes.sandbox = FakeSandbox({REF: {"1 2\n": internal()}})
    r = client.post(f"/api/teacher/tasks/{world.task.id}/reference/generate")
    assert r.status_code == 503 and len(fakes.llm.prompts) == 1


def test_put_grade_outside_course_is_404(client: TestClient, world: World) -> None:
    login(client, world.teacher)
    p = world.practice.id
    r = client.put(f"/api/teacher/grades/{world.stranger.id}/{p}", json={})
    assert r.status_code == 404
    # a group member without a course enrolment record is a student
    assert (
        client.put(f"/api/teacher/grades/{world.other.id}/{p}", json={}).status_code
        == 200
    )


def test_publish_without_lineitem_is_409(
    client: TestClient, world: World, session: Session
) -> None:
    world.practice.lineitem_url = None
    add_grade(session, world.student, world.practice, prelim_score=3.0)
    login(client, world.teacher)
    with mock.patch.object(teacher, "publish_score") as sent:
        r = publish(client, world)
    assert r.status_code == 409
    assert r.json()["detail"] == (
        "Практика не связана с журналом: откройте её из Moodle заново"
    )
    sent.assert_not_called()


def test_publish_token_failure_is_503(
    client: TestClient, world: World, session: Session
) -> None:
    grade = add_grade(session, world.student, world.practice, prelim_score=3.0)
    login(client, world.teacher)
    with (
        mock.patch.object(
            teacher, "access_token", side_effect=KeyError("access_token")
        ),
        mock.patch.object(teacher, "publish_score") as sent,
    ):
        r = publish(client, world)
    assert r.status_code == 503
    sent.assert_not_called()
    session.refresh(grade)
    assert grade.published_at is None


def test_report_late_follows_current_deadline(
    client: TestClient, world: World, session: Session
) -> None:
    session.add(
        GroupSettings(
            practice_id=world.practice.id,
            group_id=world.group.id,
            deadline=world.sub.created_at - timedelta(minutes=1),
        )
    )
    session.commit()  # sub.late is still False: no run since the deadline moved
    login(client, world.teacher)
    url = f"/api/teacher/practices/{world.practice.id}/groups/{world.group.id}/report"
    rows = {r["user"]["id"]: r for r in client.get(url).json()["rows"]}
    assert rows[world.student.id]["tasks"][0]["late"] is True


def test_student_of_two_groups_is_published_from_primary_only(
    client: TestClient, world: World, session: Session
) -> None:
    second = Group(course_id=world.practice.course_id, moodle_group_id=2, name="Б")
    session.add(second)
    session.flush()
    session.add(Membership(user_id=world.other.id, group_id=second.id))
    session.add(
        GroupSettings(
            practice_id=world.practice.id,
            group_id=second.id,
            deadline=world.other_sub.created_at - timedelta(minutes=1),
        )
    )
    add_grade(session, world.other, world.practice, prelim_score=4.0)
    login(client, world.teacher)
    p = world.practice.id
    rows = client.get(f"/api/teacher/practices/{p}/groups/{second.id}/report").json()
    row = rows["rows"][0]
    # shown in the second group, judged by the deadline of the primary one
    assert row["user"]["id"] == world.other.id and row["tasks"][0]["late"] is False
    with mock.patch.object(teacher, "publish_score") as sent:
        r = client.post(f"/api/teacher/practices/{p}/groups/{second.id}/publish")
    assert r.status_code == 200 and r.json()["sent"] == 0
    sent.assert_not_called()


def test_generated_set_starts_with_examples_from_statement(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    world.task.examples = [
        {"input": "1 2\n", "output": "3\n"},
        {"input": "2 3\n", "output": "6\n"},  # a typo in the statement
    ]
    session.commit()
    login(client, world.teacher)
    fakes.llm = FakeLLM(json_answers=(items(*FULL),))
    fakes.sandbox = ref_sandbox()
    fakes.sandbox.programs[REF]["2 3\n"] = ok("5\n")
    tests = client.post(f"/api/teacher/tasks/{world.task.id}/tests/generate").json()
    assert [t["kind"] for t in tests] == ["example", "example", "custom", *FULL]
    assert [(t["input"], t["expected"], t["valid"]) for t in tests[:2]] == [
        ("1 2\n", "3\n", True),
        ("2 3\n", "6\n", False),
    ]
    assert [t["position"] for t in tests] == list(range(1, len(tests) + 1))


def test_run_now_twice_returns_the_same_run(client: TestClient, world: World) -> None:
    login(client, world.teacher)
    url = f"/api/teacher/practices/{world.practice.id}/groups/{world.group.id}/run"
    first = client.post(url).json()["id"]
    assert client.post(url).json()["id"] == first


def test_practice_has_course_and_rule_catalog(client: TestClient, world: World) -> None:
    login(client, world.teacher)
    body = client.get(f"/api/teacher/practices/{world.practice.id}").json()
    assert body["course"] == "Алгоритмы"
    assert body["rule_catalog"]["recursion"] == "рекурсия"


def test_long_test_is_truncated_in_list_and_full_by_id(
    client: TestClient, world: World, session: Session
) -> None:
    killer = "1" * 5000
    world.task.tests[2].input = killer
    session.commit()
    login(client, world.teacher)
    tests = client.get(f"/api/teacher/tasks/{world.task.id}/tests").json()
    short, long = tests[0], tests[2]
    assert short["truncated"] is False and short["input"] == "1 2\n"
    assert long["truncated"] is True and long["input"] == killer[: teacher.PREVIEW]
    assert long["input_size"] == 5000 and long["expected_size"] == 1
    full = client.get(f"/api/teacher/tests/{long['id']}").json()
    assert full["input"] == killer and full["expected"] == "4"


def test_put_tests_by_id_keeps_text_left_out(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    fakes.sandbox = SumSandbox()
    killer = "1" * 5000
    world.task.tests[2].input = killer
    session.commit()
    login(client, world.teacher)
    url = f"/api/teacher/tasks/{world.task.id}/tests"
    old = client.get(url).json()[2]
    body = [
        {"id": old["id"], "label": "свой", "kind": "custom"},
        {"label": "новый", "kind": "custom", "input": "7 7\n", "expected": "14"},
    ]
    r = client.put(url, json=body)
    assert r.status_code == 200
    assert [t["position"] for t in r.json()] == [1, 2]
    saved = session.scalars(
        select(TestCase).where(TestCase.task_id == world.task.id)
    ).all()
    assert [(t.input, t.expected) for t in saved] == [
        (killer, "4"),
        ("7 7\n", "14"),
    ]
    r = client.put(url, json=[{"id": 10**6, "label": "x", "kind": "custom"}])
    assert r.status_code == 404


# --- manual task scores (R14 #1-2) -------------------------------------------


def second_task(session: Session, world: World) -> Task:
    task = Task(
        practice=world.practice,
        position=2,
        title="Разность",
        statement_md="",
        max_score=10.0,
    )
    session.add(task)
    session.commit()
    session.refresh(world.practice)
    return task


def put_task_scores(
    client: TestClient, world: World, scores: dict[int, float | None]
) -> Any:
    url = f"/api/teacher/grades/{world.student.id}/{world.practice.id}"
    return client.put(url, json={"task_scores": {str(k): v for k, v in scores.items()}})


def test_task_score_edited_twice_uses_the_last(
    client: TestClient, world: World, session: Session
) -> None:
    t2 = second_task(session, world)
    t1 = world.task.id
    add_grade(
        session,
        world.student,
        world.practice,
        task_scores={str(t1): 5.0, str(t2.id): 10.0},
        prelim_score=15.0,
    )
    login(client, world.teacher)
    assert put_task_scores(client, world, {t1: 2}).json()["final_score"] == 12
    r = put_task_scores(client, world, {t1: 3.5})
    assert r.status_code == 200
    assert r.json()["final_score"] == 13.5
    assert r.json()["manual_task_scores"] == {str(t1): 3.5}
    # both tasks edited, then one edit removed
    assert put_task_scores(client, world, {t2.id: 7}).json()["final_score"] == 10.5
    r = put_task_scores(client, world, {t1: None})
    assert r.json()["manual_task_scores"] == {str(t2.id): 7}
    assert r.json()["final_score"] == 12
    # all edits removed: back to the preliminary score
    assert put_task_scores(client, world, {t2.id: None}).json()["final_score"] is None


def test_task_score_out_of_range_is_422(
    client: TestClient, world: World, session: Session
) -> None:
    login(client, world.teacher)
    assert put_task_scores(client, world, {world.task.id: 5.5}).status_code == 422
    assert put_task_scores(client, world, {world.task.id: -1}).status_code == 422
    assert put_task_scores(client, world, {999: 1}).status_code == 422
    assert session.scalars(select(Grade)).first() is None


def test_explicit_final_score_wins_over_task_sum(
    client: TestClient, world: World, session: Session
) -> None:
    add_grade(session, world.student, world.practice, prelim_score=5.0)
    login(client, world.teacher)
    url = f"/api/teacher/grades/{world.student.id}/{world.practice.id}"
    body = {"task_scores": {str(world.task.id): 2}, "final_score": 4}
    assert client.put(url, json=body).json()["final_score"] == 4
    # an emptied total falls back to the task sum, not to the run score
    assert client.put(url, json={"final_score": None}).json()["final_score"] == 2


def test_report_and_snapshot_show_manual_task_score(
    client: TestClient, world: World, session: Session
) -> None:
    grade = add_grade(
        session,
        world.student,
        world.practice,
        task_scores={str(world.task.id): 5.0},
        prelim_score=5.0,
    )
    login(client, world.teacher)
    put_task_scores(client, world, {world.task.id: 3})
    url = f"/api/teacher/practices/{world.practice.id}/groups/{world.group.id}/report"
    row = next(
        r for r in client.get(url).json()["rows"] if r["user"]["id"] == world.student.id
    )
    assert (row["tasks"][0]["score"], row["tasks"][0]["manual_score"]) == (5.0, 3)
    with mock.patch.object(teacher, "publish_score") as sent:
        assert publish(client, world).json()["sent"] == 1
    assert sent.call_args.args[2] == 3
    session.refresh(grade)
    assert grade.published_score == 3
    assert grade.published_details[str(world.task.id)]["score"] == 3


# --- answers a person wrote, checked by the reference ------------------------


class SumSandbox:
    """The world's reference (REF) on any input: the sum, "tle" runs out of time,
    "down" is a sandbox failure, anything else that is not numbers crashes."""

    name = "fake"
    # what the teacher API asks every sandbox: as in tests/test_testgen.py FakeSandbox
    max_memory_mb = FakeSandbox.max_memory_mb
    max_time_ms = FakeSandbox.max_time_ms

    def languages(self) -> list[str]:
        return list(VARIANTS)

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def run_many(
        self, lang: str, source: str, stdins: list[str], limits: Any
    ) -> list[RunResult]:
        assert source == REF
        self.calls.append(stdins)
        return [self._one(s) for s in stdins]

    @staticmethod
    def _one(stdin: str) -> RunResult:
        if stdin.strip() == "tle":
            return tle()
        if stdin.strip() == "down":
            return RunResult("internal", "", "", "", None, None, 0)
        try:
            return ok(f"{sum(map(int, stdin.split()))}\n")
        except ValueError:
            return RunResult("re", "", "ValueError", "", 5, 1000, 10)


def put_one(client: TestClient, world: World, stdin: str, answer: str) -> dict:
    """Keeps the world's three tests and adds a custom one; returns the new test."""
    url = f"/api/teacher/tasks/{world.task.id}/tests"
    old = [{"id": t.id, "label": t.label, "kind": t.kind} for t in world.task.tests]
    new = {"label": "мой", "kind": "custom", "input": stdin, "expected": answer}
    r = client.put(url, json=[*old, new])
    assert r.status_code == 200
    return r.json()[-1]


def test_put_tests_flags_a_wrong_answer(
    client: TestClient, world: World, fakes: type[Holder]
) -> None:
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    test = put_one(client, world, "2 3\n", "6")
    assert (test["expected"], test["valid"]) == ("6", False)
    assert test["invalid_reason"] == "ответ не совпадает с эталоном"
    assert test["reference_output"] == "5\n" and test["ref_checked"] is True
    # only the new test and the statement examples ran, not the saved ones
    # only the new test ran: not the saved ones, not the statement examples
    assert fakes.sandbox.calls == [["2 3\n"]]


def test_put_tests_keeps_a_right_answer_valid(
    client: TestClient, world: World, fakes: type[Holder]
) -> None:
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    test = put_one(client, world, "2 3\n", "5")
    assert (test["valid"], test["invalid_reason"], test["reference_output"]) == (
        True,
        "",
        None,
    )


def test_put_tests_reference_out_of_limits(
    client: TestClient, world: World, fakes: type[Holder]
) -> None:
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    test = put_one(client, world, "tle\n", "1")
    assert (test["valid"], test["invalid_reason"]) == (False, "эталон: TLE")


def test_put_tests_sandbox_down_saves_unchecked(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    test = put_one(client, world, "down\n", "1")
    assert (test["expected"], test["valid"], test["ref_checked"]) == ("1", True, False)
    # the next save tries again even though the test did not change
    url = f"/api/teacher/tasks/{world.task.id}/tests"
    body = [
        {"id": t["id"], "label": t["label"], "kind": t["kind"]}
        for t in client.get(url).json()
    ]
    client.put(url, json=body)
    assert fakes.sandbox.calls[-1] == ["down\n"]


def test_put_tests_without_reference_checks_nothing(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    world.task.reference_source = None
    world.task.reference_lang = None
    session.commit()
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    test = put_one(client, world, "2 3\n", "6")
    assert (test["valid"], test["ref_checked"]) == (True, True)
    assert fakes.sandbox.calls == []


def test_keep_own_answer(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    test = put_one(client, world, "2 3\n", "6")
    r = client.post(f"/api/teacher/tests/{test['id']}/keep")
    assert r.status_code == 200
    kept = r.json()
    assert (kept["expected"], kept["valid"], kept["invalid_reason"]) == ("6", True, "")
    assert kept["reference_output"] is None
    # an unchanged kept test is not checked again on the next save
    calls = len(fakes.sandbox.calls)
    url = f"/api/teacher/tasks/{world.task.id}/tests"
    body = [
        {
            "id": t["id"],
            "label": t["label"],
            "kind": t["kind"],
            "valid": t["valid"],
            "invalid_reason": t["invalid_reason"],
        }
        for t in client.get(url).json()
    ]
    assert client.put(url, json=body).json()[-1]["valid"] is True
    assert len(fakes.sandbox.calls) == calls


def test_take_reference_answer(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    test = put_one(client, world, "2 3\n", "6")
    calls = len(fakes.sandbox.calls)
    r = client.post(f"/api/teacher/tests/{test['id']}/take-reference")
    assert r.status_code == 200
    taken = r.json()
    assert (taken["expected"], taken["valid"], taken["invalid_reason"]) == (
        "5\n",
        True,
        "",
    )
    assert taken["reference_output"] is None
    assert len(fakes.sandbox.calls) == calls  # the saved answer was whole
    session.refresh(world.sub)
    assert world.sub.status == "uploaded"


def test_take_reference_answer_reruns_a_cut_one(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    test = put_one(client, world, "2 3\n", "6")
    row = session.get(TestCase, test["id"])
    assert row is not None
    row.reference_output = "x" * REFERENCE_OUTPUT_MAX  # as if cut
    session.commit()
    r = client.post(f"/api/teacher/tests/{test['id']}/take-reference")
    assert r.json()["expected"] == "5\n"
    assert fakes.sandbox.calls[-1] == ["2 3\n"]


def test_take_reference_answer_needs_a_reference(
    client: TestClient, world: World, session: Session
) -> None:
    world.task.reference_source = None
    world.task.reference_lang = None
    session.commit()
    login(client, world.teacher)
    r = client.post(f"/api/teacher/tests/{world.task.tests[2].id}/take-reference")
    assert r.status_code == 409


@pytest.mark.parametrize("action", ["keep", "take-reference"])
def test_answer_choice_during_running_batch_is_409(
    client: TestClient, world: World, session: Session, action: str
) -> None:
    session.add(
        BatchRun(
            practice_id=world.practice.id,
            group_id=world.group.id,
            scheduled_at=datetime.now(UTC),
            status="running",
        )
    )
    session.commit()
    login(client, world.teacher)
    r = client.post(f"/api/teacher/tests/{world.task.tests[2].id}/{action}")
    assert r.status_code == 409


def test_put_tests_checks_with_the_app_session(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    """The app's sessions keep objects after commit (expire_on_commit=False): the
    check must see the tests just saved, not the list loaded before."""
    session.expire_on_commit = False
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    test = put_one(client, world, "2 3\n", "6")
    assert test["invalid_reason"] == "ответ не совпадает с эталоном"


# --- review of PR #16 ----------------------------------------------------------


def url_of_tests(world: World) -> str:
    return f"/api/teacher/tasks/{world.task.id}/tests"


def ids_only(tests: list[dict], **extra: Any) -> list[dict]:
    return [
        {"id": t["id"], "label": t["label"], "kind": t["kind"], **extra} for t in tests
    ]


def test_stale_tab_cannot_clear_a_flag(
    client: TestClient, world: World, fakes: type[Holder]
) -> None:
    """valid and invalid_reason are the server's: a tab loaded before the check
    sends valid=true for an unchanged test, the reference's flag stays."""
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    put_one(client, world, "2 3\n", "6")
    tests = client.get(url_of_tests(world)).json()
    after = client.put(
        url_of_tests(world), json=ids_only(tests, valid=True, invalid_reason="")
    ).json()[-1]
    assert (after["valid"], after["invalid_reason"]) == (
        False,
        "ответ не совпадает с эталоном",
    )
    assert after["reference_output"] == "5\n"


def test_changed_input_with_sandbox_down_is_unchecked_not_flagged(
    client: TestClient, world: World, fakes: type[Holder]
) -> None:
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    put_one(client, world, "2 3\n", "6")  # flagged
    tests = client.get(url_of_tests(world)).json()
    body = ids_only(tests[:-1])
    # the tab still holds the old flag: only the input was edited
    body.append(
        {
            "id": tests[-1]["id"],
            "label": "мой",
            "kind": "custom",
            "input": "down\n",
            "valid": False,
            "invalid_reason": "ответ не совпадает с эталоном",
        }
    )
    after = client.put(url_of_tests(world), json=body).json()[-1]
    assert (after["valid"], after["invalid_reason"]) == (True, "")
    assert (after["ref_checked"], after["reference_output"]) == (False, None)


def test_hand_edited_generated_test_becomes_custom_and_keeps_its_answer(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    """Its answer is the teacher's now: a new reference checks it, never rewrites it."""
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    tests = client.get(url_of_tests(world)).json()
    body = ids_only(tests)
    body[1] = {**body[1], "input": "0 0\n", "expected": "1"}  # the edge test
    saved = client.put(url_of_tests(world), json=body).json()[1]
    assert saved["kind"] == "custom"
    assert saved["invalid_reason"] == "ответ не совпадает с эталоном"
    r = client.put(
        f"/api/teacher/tasks/{world.task.id}/reference",
        json={"lang": "python", "source": REF},
    )
    assert r.status_code == 200
    row = session.get(TestCase, saved["id"])
    assert row is not None
    session.refresh(row)
    assert (row.expected, row.valid) == ("1", False)


class DownSandbox:
    name = "fake"
    # what the teacher API asks every sandbox: as in tests/test_testgen.py FakeSandbox
    max_memory_mb = FakeSandbox.max_memory_mb
    max_time_ms = FakeSandbox.max_time_ms

    def languages(self) -> list[str]:
        return list(VARIANTS)

    async def run_many(
        self, lang: str, source: str, stdins: list[str], limits: Any
    ) -> list[RunResult]:
        return [RunResult("internal", "", "", "", None, None, 0) for _ in stdins]


def test_reference_saved_without_sandbox_when_only_custom_tests(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    """Nothing to recompute: the reference is saved, custom answers wait for it."""
    example, edge, _ = world.task.tests
    session.query(TestRun).filter(TestRun.test_id.in_([example.id, edge.id])).delete()
    session.delete(example)
    session.delete(edge)
    session.commit()
    fakes.sandbox = DownSandbox()
    login(client, world.teacher)
    r = client.put(
        f"/api/teacher/tasks/{world.task.id}/reference",
        json={"lang": "python", "source": "print(4)"},
    )
    assert r.status_code == 200
    session.refresh(world.task)
    assert world.task.reference_source == "print(4)"
    [custom] = world.task.tests
    session.refresh(custom)
    assert (custom.valid, custom.ref_checked, custom.expected) == (True, False, "4")


def test_reference_not_saved_without_sandbox_when_answers_need_it(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    """Generated tests and examples take their answers from the reference: 503."""
    fakes.sandbox = DownSandbox()
    login(client, world.teacher)
    r = client.put(
        f"/api/teacher/tasks/{world.task.id}/reference",
        json={"lang": "python", "source": "print(4)"},
    )
    assert r.status_code == 503
    session.refresh(world.task)
    assert world.task.reference_source == REF


def test_put_tests_writes_off_the_event_loop(
    client: TestClient, world: World, fakes: type[Holder]
) -> None:
    """Deleting and inserting tests (a killer is up to ~4 MB) runs in a worker thread:
    student submissions are not held up meanwhile."""
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    seen: list[str] = []
    real = teacher.run_in_threadpool

    async def spy(fn: Any, *args: Any, **kwargs: Any) -> Any:
        seen.append(fn.__name__)
        return await real(fn, *args, **kwargs)

    with mock.patch.object(teacher, "run_in_threadpool", spy):
        put_one(client, world, "2 3\n", "6")
    # the reference's verdicts are stored and the set is read back there too: on
    # the event loop only the sandbox call is left
    assert seen == ["_save_tests", "_store_answers", "_tests_out"]


def test_put_tests_reads_the_tests_no_more_than_needed(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    """A killer is up to ~4 MB. One read for the old set, one after the check to
    see nothing changed meanwhile, one for the answer: the check takes what it
    needs from the rows just written, not from a read of them."""
    from sqlalchemy import event

    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    old = [{"id": t.id, "label": t.label, "kind": t.kind} for t in world.task.tests]
    new = {"label": "мой", "kind": "custom", "input": "2 3\n", "expected": "6"}
    session.expire_all()  # the app reads the task as a request of its own does
    reads: list[str] = []

    def count(conn: Any, cursor: Any, sql: str, *args: Any) -> None:
        if sql.lstrip().upper().startswith("SELECT") and "FROM test_cases" in sql:
            reads.append(sql)

    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", count)
    try:
        r = client.put(url_of_tests(world), json=[*old, new])
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert r.status_code == 200
    assert r.json()[-1]["invalid_reason"] == "ответ не совпадает с эталоном"
    assert len(reads) == 3


def test_batch_finished_during_the_check_is_rerun(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    """The save drops the runs; a batch that ran and finished while the reference
    was checking judged by the answers before the check: its runs go too."""

    class BatchMeanwhile(SumSandbox):
        async def run_many(
            self, lang: str, source: str, stdins: list[str], limits: Any
        ) -> list[RunResult]:
            task = session.get(Task, world.task.id)
            sub = session.get(Submission, world.sub.id)
            assert task is not None and sub is not None
            session.add_all(
                TestRun(submission_id=sub.id, test_id=t.id, verdict="OK")
                for t in task.tests
            )
            sub.status = "judged"
            session.commit()
            return await super().run_many(lang, source, stdins, limits)

    fakes.sandbox = BatchMeanwhile()
    login(client, world.teacher)
    test = put_one(client, world, "2 3\n", "6")

    assert test["invalid_reason"] == "ответ не совпадает с эталоном"
    session.expire_all()
    sub = session.get(Submission, world.sub.id)
    assert sub is not None
    assert (sub.status, sub.runs) == ("uploaded", [])


def test_put_tests_invalidates_runs_once(
    client: TestClient, world: World, fakes: type[Holder]
) -> None:
    fakes.sandbox = SumSandbox()
    login(client, world.teacher)
    with mock.patch.object(
        teacher, "invalidate_task_runs", wraps=teacher.invalidate_task_runs
    ) as invalidate:
        put_one(client, world, "2 3\n", "6")
    assert invalidate.call_count == 1


def test_reference_named_with_its_version(client: TestClient, world: World) -> None:
    """The «Тесты» tab names the reference as the work page names a language."""
    login(client, world.teacher)
    task = client.get(f"/api/teacher/practices/{world.practice.id}").json()["tasks"][0]
    assert task["reference_name"] == "Python 3.12.3"


def test_work_tests_carry_previews_and_the_failed_output(
    client: TestClient, world: World, session: Session
) -> None:
    """The work page lists every test with a short input, answer and the student's
    output where it failed; a killer is not sent whole on every open."""
    killer = "1" * 5000
    world.task.tests[0].input = killer
    wa = next(r for r in world.sub.runs if r.verdict == "WA")
    wa.output = "5\n"
    session.commit()
    login(client, world.teacher)
    tests = client.get(f"/api/teacher/submissions/{world.sub.id}").json()["tests"]
    first, _, custom = tests
    assert first["input"] == killer[: teacher.PREVIEW] and first["truncated"]
    assert first["output"] is None  # passed: nothing to show besides the answer
    assert (custom["verdict"], custom["output"], custom["truncated"]) == (
        "WA",
        "5\n",
        False,
    )


def test_run_in_full(client: TestClient, world: World, session: Session) -> None:
    killer = "1" * 5000
    world.task.tests[0].input = killer
    session.commit()
    login(client, world.teacher)
    url = f"/api/teacher/submissions/{world.sub.id}/runs/{world.task.tests[0].id}"
    full = client.get(url).json()
    assert (full["input"], full["expected"], full["output"]) == (killer, "3", None)
    missing = f"/api/teacher/submissions/{world.sub.id}/runs/{10**6}"
    assert client.get(missing).status_code == 404
