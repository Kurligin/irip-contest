from collections.abc import Iterator
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest import mock

import httpx
import pytest
import respx
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.api import materials, student, teacher
from app.config import get_settings
from app.db import get_session
from app.judging.grade import snapshot_for_publish
from app.models import (
    AiSolution,
    Course,
    GenerationJob,
    Grade,
    Material,
    Task,
    TestCase,
)
from tests.api import test_teacher
from tests.api.test_teacher import Holder, World, login
from tests.test_materials import SECTIONS, make_docx
from tests.test_taskgen import DownLLM, draft, sums
from tests.test_testgen import FULL, FakeLLM, FakeSandbox, items

# fixtures of the teacher API tests: the course, practice, users and fakes
world = test_teacher.world
fakes = test_teacher.fakes

MOODLE = "http://moodle.test"


@pytest.fixture
def client(session: Session, fakes: type[Holder]) -> Iterator[TestClient]:
    probe = FastAPI()
    probe.add_middleware(SessionMiddleware, secret_key=get_settings().secret_key)
    for r in (teacher.router, materials.router, student.router):
        probe.include_router(r)
    probe.dependency_overrides[get_session] = lambda: session
    probe.dependency_overrides[teacher.llm_dep] = lambda: fakes.llm
    probe.dependency_overrides[teacher.sandbox_dep] = lambda: fakes.sandbox

    @probe.get("/test-login/{user_id}")
    def test_login(user_id: int, request: Request) -> None:
        request.session["user_id"] = user_id

    with (
        mock.patch.object(materials, "SessionLocal", lambda: nullcontext(session)),
        mock.patch.object(teacher, "access_token", return_value="tok"),
    ):
        yield TestClient(probe)


@pytest.fixture
def no_moodle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "moodle_url", "")
    monkeypatch.setattr(get_settings(), "moodle_ws_token", "")


@pytest.fixture
def with_moodle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "moodle_url", MOODLE)
    monkeypatch.setattr(get_settings(), "moodle_ws_token", "tok")


def upload(client: TestClient, practice_id: int, name: str, data: bytes) -> Any:
    return client.post(
        f"/api/teacher/practices/{practice_id}/materials/own",
        files={"file": (name, data)},
    )


def make_draft(session: Session, w: World) -> Task:
    task = Task(
        practice_id=w.practice.id,
        position=2,
        title="Черновик",
        max_score=3.0,
        draft=True,
        draft_note="эталон не прошёл примеры",
    )
    session.add(task)
    session.commit()
    session.expire(w.practice)
    return task


def endpoints(w: World, material_id: int, job_id: int) -> list[tuple[str, str]]:
    p = w.practice.id
    return [
        ("GET", f"/api/teacher/practices/{p}/materials/tree"),
        ("GET", f"/api/teacher/practices/{p}/materials/own"),
        ("POST", f"/api/teacher/practices/{p}/materials/own"),
        ("DELETE", f"/api/teacher/materials/{material_id}"),
        ("POST", f"/api/teacher/practices/{p}/generate"),
        ("GET", f"/api/teacher/generation/{job_id}"),
        ("GET", f"/api/teacher/practices/{p}/generation"),
        ("POST", f"/api/teacher/tasks/{w.task.id}/publish"),
    ]


def test_student_and_other_teacher_get_403(
    client: TestClient, world: World, session: Session
) -> None:
    own = Material(
        course_id=world.practice.course_id,
        practice_id=world.practice.id,
        source="upload",
        key="k",
        name="a.txt",
        text="текст",
    )
    job = GenerationJob(practice_id=world.practice.id)
    session.add_all([own, job])
    session.commit()
    for user in (world.student, world.stranger):
        login(client, user)
        for method, url in endpoints(world, own.id, job.id):
            r = client.request(method, url, data={"prompt": "x"})
            assert r.status_code == 403, (user.name, url)
    assert session.get(Material, own.id) is not None


def test_tree_without_moodle_token_is_empty_with_a_reason(
    client: TestClient, world: World, no_moodle: None
) -> None:
    login(client, world.teacher)
    r = client.get(f"/api/teacher/practices/{world.practice.id}/materials/tree")
    assert r.status_code == 200
    assert r.json() == {
        "nodes": [],
        "reason": "СДО не подключено: нет токена веб-сервисов",
    }


@respx.mock
def test_tree_when_moodle_refuses_is_empty_with_a_reason(
    client: TestClient, world: World, with_moodle: None
) -> None:
    respx.post(f"{MOODLE}/webservice/rest/server.php").mock(
        return_value=httpx.Response(
            200, json={"exception": "x", "errorcode": "accessexception"}
        )
    )
    login(client, world.teacher)
    r = client.get(f"/api/teacher/practices/{world.practice.id}/materials/tree")
    assert r.status_code == 200
    assert r.json()["nodes"] == [] and "веб-сервису" in r.json()["reason"]


def test_tree_from_moodle(
    client: TestClient,
    world: World,
    monkeypatch: pytest.MonkeyPatch,
    with_moodle: None,
) -> None:
    async def fake_tree(_client: object, course: Course) -> list:
        assert course.lti_context_id == "c1"
        return SECTIONS

    monkeypatch.setattr(materials, "course_tree", fake_tree)
    world.practice.lti_resource_link_id = "77"
    login(client, world.teacher)

    nodes = client.get(
        f"/api/teacher/practices/{world.practice.id}/materials/tree"
    ).json()["nodes"]

    assert [(n["id"], n["checked"]) for n in nodes] == [("s1", False), ("s2", True)]
    folder = nodes[0]["children"][1]
    assert folder["children"][0] == {
        "id": "11:/p1.docx",
        "kind": "file",
        "type": "docx",
        "name": "p1.docx",
        "path": "Материалы / Практики",
        "has_text": True,
        "checked": False,
        "children": [],
    }


def test_own_materials_upload_list_delete(
    client: TestClient, world: World, session: Session
) -> None:
    login(client, world.teacher)
    p = world.practice.id
    r = upload(client, p, "лекция.docx", make_docx("Дейкстра", "Куча"))
    assert r.status_code == 201
    item = r.json()
    assert item["name"] == "лекция.docx" and item["chars"] == len("Дейкстра\nКуча")
    assert session.get(Material, item["id"]).text == "Дейкстра\nКуча"

    assert upload(client, p, "a.exe", b"MZ").status_code == 422
    assert upload(client, p, "scan.pdf", b"%PDF-1.4 junk").status_code == 422
    with mock.patch.object(materials, "MAX_FILE_BYTES", 10):
        assert upload(client, p, "big.txt", b"x" * 11).status_code == 413

    own = client.get(f"/api/teacher/practices/{p}/materials/own").json()
    assert [m["id"] for m in own] == [item["id"]]
    assert client.delete(f"/api/teacher/materials/{item['id']}").status_code == 204
    assert client.get(f"/api/teacher/practices/{p}/materials/own").json() == []


def generate(client: TestClient, w: World, **kw: object) -> Any:
    body = {"prompt": "сумма двух чисел", "difficulty": "easy", "count": 1, **kw}
    return client.post(f"/api/teacher/practices/{w.practice.id}/generate", json=body)


def test_generation_makes_a_draft_with_tests(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    login(client, world.teacher)
    own = upload(client, world.practice.id, "l.txt", "Сумма чисел".encode()).json()
    fakes.llm = FakeLLM(json_answers=(draft(), items(*FULL)), code_answers=("SECOND",))
    fakes.sandbox = FakeSandbox({"REF": sums(), "SECOND": sums()})

    r = generate(client, world, own_ids=[own["id"]])

    assert r.status_code == 202
    job = client.get(f"/api/teacher/generation/{r.json()['id']}").json()
    assert job["status"] == "done" and job["stage"] == "Готово"
    assert job["error"] == "" and job["skipped"] == []
    [task_id] = job["task_ids"]
    task = session.get(Task, task_id)
    assert task.draft and task.draft_note == "" and not task.starred
    assert task.position == 2 and task.max_score == world.task.max_score
    tests = session.scalars(select(TestCase).where(TestCase.task_id == task_id))
    assert len(tests.all()) == 8
    seconds = session.scalars(
        select(AiSolution.source).where(AiSolution.task_id == task_id)
    ).all()
    assert seconds == ["SECOND"]
    assert "Сумма чисел" in fakes.llm.prompts[0]
    last = client.get(f"/api/teacher/practices/{world.practice.id}/generation")
    assert last.json()["id"] == job["id"]
    tasks = client.get(f"/api/teacher/practices/{world.practice.id}").json()["tasks"]
    assert [(t["id"], t["draft"]) for t in tasks] == [
        (world.task.id, False),
        (task_id, True),
    ]


def test_generation_with_model_down_fails_with_a_message(
    client: TestClient, world: World, fakes: type[Holder]
) -> None:
    login(client, world.teacher)
    fakes.llm = DownLLM()
    job = generate(client, world).json()
    job = client.get(f"/api/teacher/generation/{job['id']}").json()
    assert job["status"] == "failed"
    assert job["error"] == "Нейросеть недоступна, попробуйте позже"


def test_generation_keeps_going_past_a_bad_draft(
    client: TestClient, world: World, session: Session, fakes: type[Holder]
) -> None:
    login(client, world.teacher)
    fakes.llm = FakeLLM(
        json_answers=(draft(examples=[]), draft(reference="BAD")),
        code_answers=("BAD",),
    )
    fakes.sandbox = FakeSandbox({"BAD": {"1 2\n": sums()["0 0\n"]}})

    job = generate(client, world, count=2).json()
    job = client.get(f"/api/teacher/generation/{job['id']}").json()

    assert job["status"] == "done" and len(job["task_ids"]) == 1
    assert job["skipped"] == [
        "задача 1: нейросеть вернула задачу без названия, условия или примеров"
    ]
    note = session.get(Task, job["task_ids"][0]).draft_note
    assert note.startswith("эталон не прошёл примеры")


def test_generation_refuses_foreign_material_and_a_second_run(
    client: TestClient, world: World, session: Session
) -> None:
    login(client, world.teacher)
    assert generate(client, world, own_ids=[999]).status_code == 404
    session.add(GenerationJob(practice_id=world.practice.id))
    session.commit()
    assert generate(client, world).status_code == 409
    # a run cut by a restart does not block a new one
    stale = datetime.now(UTC) - timedelta(hours=1)
    for job in session.scalars(select(GenerationJob)):
        job.created_at = stale
    session.commit()
    last = client.get(f"/api/teacher/practices/{world.practice.id}/generation")
    assert last.json()["status"] == "failed"


def test_draft_is_hidden_from_students_report_and_grades(
    client: TestClient, world: World, session: Session
) -> None:
    task = make_draft(session, world)
    login(client, world.student)
    listed = client.get(f"/api/practices/{world.practice.id}").json()["tasks"]
    assert [t["id"] for t in listed] == [world.task.id]
    assert client.get(f"/api/tasks/{task.id}").status_code == 404
    r = client.post(
        f"/api/tasks/{task.id}/submissions", json={"lang": "python", "source": "x"}
    )
    assert r.status_code == 404

    login(client, world.teacher)
    assert client.get(f"/api/tasks/{task.id}").status_code == 200  # a preview
    p, g = world.practice.id, world.group.id
    rows = client.get(f"/api/teacher/practices/{p}/groups/{g}/report").json()["rows"]
    assert {t["task_id"] for row in rows for t in row["tasks"]} == {world.task.id}
    url = f"/api/teacher/grades/{world.student.id}/{p}"
    assert client.put(url, json={"task_scores": {task.id: 1}}).status_code == 422
    # the draft's 3 points are not in the maximum
    assert client.put(url, json={"final_score": 5.5}).status_code == 422
    grade = Grade(user_id=world.student.id, practice_id=p)
    session.add(grade)
    session.flush()
    snapshot_for_publish(session, grade)
    assert set(grade.published_details) == {str(world.task.id)}


def test_publish_makes_the_task_visible(
    client: TestClient, world: World, session: Session
) -> None:
    task = make_draft(session, world)
    login(client, world.teacher)
    r = client.post(f"/api/teacher/tasks/{task.id}/publish")
    assert r.status_code == 200 and r.json()["draft"] is False
    assert r.json()["draft_note"] == ""
    login(client, world.student)
    assert client.get(f"/api/tasks/{task.id}").status_code == 200
    listed = client.get(f"/api/practices/{world.practice.id}").json()["tasks"]
    assert [t["id"] for t in listed] == [world.task.id, task.id]
