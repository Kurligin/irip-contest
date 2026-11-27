from collections.abc import Iterator
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest import mock

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.api import teacher
from app.config import get_settings
from app.db import get_session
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
from app.sandbox.base import RunResult
from tests.test_testgen import FULL, FakeLLM, FakeSandbox, items, ok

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
    with mock.patch.object(teacher, "SessionLocal", lambda: nullcontext(session)):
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
        ("PUT", f"/api/teacher/tasks/{t}/tests"),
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
    client: TestClient, world: World, session: Session
) -> None:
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
    new = "print(-1)"
    fakes.sandbox = FakeSandbox({new: {"0 0\n": ok("-1\n")}})
    r = client.put(
        f"/api/teacher/tasks/{world.task.id}/reference",
        json={"lang": "python", "source": new},
    )
    assert r.status_code == 200
    session.refresh(world.task)
    assert world.task.reference_source == new
    edge = world.task.tests[1]
    session.refresh(edge)
    # only the generated test is rerun; example and custom keep their expected
    assert (edge.expected, edge.valid) == ("-1\n", True)
    assert world.task.tests[2].expected == "4"
    session.refresh(world.sub)
    assert world.sub.status == "uploaded"


def ref_sandbox() -> FakeSandbox:
    inputs = [t["input"] for t in items(*FULL)["tests"]]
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
    inputs = [t["input"] for t in items(*FULL)["tests"]]
    fakes.sandbox = FakeSandbox({REF: {s: internal() for s in inputs}})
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
            "run_hour": None,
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
    assert row["tasks"][0] | {"findings": None} == {
        "task_id": world.task.id,
        "submission_id": world.sub.id,
        "passed": 1,
        "total": 2,
        "failed_labels": ["свой"],
        "score": 2.5,
        "late": False,
        "ai_level": "strong",
        "findings": None,
        "similar_to": [],
    }
    absent = full["rows"][2]["tasks"][0]
    assert absent["submission_id"] is None and absent["total"] == 0

    flagged = client.get(url, params={"flagged": "true"}).json()
    assert [r["user"]["name"] for r in flagged["rows"]] == ["Орлова"]
    assert flagged["summary"] == full["summary"]


def test_submission_detail(client: TestClient, world: World) -> None:
    login(client, world.teacher)
    r = client.get(f"/api/teacher/submissions/{world.sub.id}")
    assert r.status_code == 200
    data = r.json()
    assert data["source"] == "a" and data["user"]["name"] == "Орлова"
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
        "skipped_locked": 1,
        "skipped_overridden": 0,
        "failed": 0,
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
