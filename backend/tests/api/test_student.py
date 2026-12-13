import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from unittest import mock

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import ORMExecuteState, Session
from starlette.middleware.sessions import SessionMiddleware

from app.api import student
from app.config import get_settings
from app.db import get_session
from app.judging.grade import snapshot_for_publish
from app.main import app
from app.models import (
    Analysis,
    Course,
    CourseStudent,
    CourseTeacher,
    ExampleCheck,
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

WAITING = "Ожидает проверки"


@dataclass
class World:
    student: User
    other: User
    outsider: User
    teacher: User
    group: Group
    practice: Practice
    task: Task
    second: Task


@pytest.fixture
def client(session: Session) -> TestClient:
    probe = FastAPI()
    probe.add_middleware(SessionMiddleware, secret_key=get_settings().secret_key)
    probe.include_router(student.router)
    probe.dependency_overrides[get_session] = lambda: session

    @probe.get("/test-login/{user_id}")
    def login(user_id: int, request: Request) -> None:
        request.session["user_id"] = user_id

    return TestClient(probe)


@pytest.fixture
def world(session: Session) -> World:
    course = Course(lti_context_id="c1", title="Алгоритмы")
    foreign = Course(lti_context_id="c2", title="Другой курс")
    group = Group(course=course, moodle_group_id=1, name="БСБО-01-24")
    foreign_group = Group(course=foreign, moodle_group_id=2, name="БСБО-02-24")
    practice = Practice(course=course, lti_resource_link_id="r1", title="Практика 1")
    task = Task(
        practice=practice,
        position=1,
        title="Сумма",
        statement_md="Сложите два числа",
        examples=[{"input": "1 2", "output": "3"}],
        max_score=5.0,
        languages=["python", "cpp"],
        reference_lang="python",
        reference_source="print(sum(map(int, input().split())))",
    )
    task.tests = [
        TestCase(position=1, kind="example", input="1 2", expected="3"),
        TestCase(position=2, kind="edge", input="0 0", expected="0"),
    ]
    second = Task(practice=practice, position=2, title="Только C++", max_score=5.0)
    second.languages = ["cpp"]
    users = [
        User(lti_sub=s, name=n)
        for s, n in [("s", "Орлова"), ("o", "Петров"), ("x", "Чужой"), ("t", "Препод")]
    ]
    session.add_all([course, foreign, group, foreign_group, practice, *users])
    session.flush()
    stud, other, outsider, teacher = users
    session.add_all(
        [
            Membership(user_id=stud.id, group_id=group.id),
            Membership(user_id=other.id, group_id=group.id),
            Membership(user_id=outsider.id, group_id=foreign_group.id),
            CourseTeacher(user_id=teacher.id, course_id=course.id),
        ]
    )
    session.commit()
    return World(stud, other, outsider, teacher, group, practice, task, second)


def login(client: TestClient, user: User) -> None:
    client.get(f"/test-login/{user.id}")


def submit_file(
    client: TestClient, task: Task, name: str, data: bytes
) -> tuple[int, dict]:
    r = client.post(f"/api/tasks/{task.id}/submissions", files={"file": (name, data)})
    return r.status_code, r.json()


def publish(session: Session, w: World, score: float, comment: str) -> Grade:
    grade = session.scalars(
        select(Grade).where(Grade.user_id == w.student.id)
    ).one_or_none() or Grade(user_id=w.student.id, practice_id=w.practice.id)
    session.add(grade)
    grade.task_scores = {str(w.task.id): score}
    grade.prelim_score = score
    grade.final_comment = comment
    session.flush()
    snapshot_for_publish(session, grade)
    session.commit()
    return grade


def test_router_is_wired_into_the_app() -> None:
    with TestClient(app) as c:
        assert c.get("/api/tasks/1").status_code == 401


def test_submit_code_returns_uploaded_text(
    client: TestClient, session: Session, world: World
) -> None:
    login(client, world.student)
    r = client.post(
        f"/api/tasks/{world.task.id}/submissions",
        json={"lang": "python", "source": "print(1)"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["status_text"] == WAITING
    assert set(body) == {
        "id",
        "created_at",
        "status_text",
        "lang",
        "lang_name",
        "examples",
        "already_sent",
    }
    assert (body["lang"], body["lang_name"]) == ("python312", "Python 3.12.3")
    sub = session.get(Submission, body["id"])
    assert sub is not None
    assert (sub.user_id, sub.lang, sub.source, sub.late) == (
        world.student.id,
        "python312",
        "print(1)",
        False,
    )


def test_submit_ipynb_converted(
    client: TestClient, session: Session, world: World
) -> None:
    nb = {
        "nbformat": 4,
        "cells": [
            {"cell_type": "code", "source": ["!pip install numpy\n", "x = 1\n"]},
            {"cell_type": "markdown", "source": "заметки"},
            {"cell_type": "code", "source": "%timeit x\nprint(x)"},
        ],
    }
    login(client, world.student)
    code, body = submit_file(client, world.task, "solve.ipynb", json.dumps(nb).encode())
    assert code == 201
    sub = session.get(Submission, body["id"])
    assert sub is not None
    assert sub.lang == "python312"
    assert sub.filename == "solve.ipynb"
    assert "pip" not in sub.source and "%" not in sub.source
    assert "x = 1" in sub.source and "print(x)" in sub.source


def test_submit_cp1251_file(client: TestClient, session: Session, world: World) -> None:
    login(client, world.student)
    data = "// решение\nint main() {}\n".encode("cp1251")
    code, body = submit_file(client, world.task, "main.cpp", data)
    assert code == 201
    sub = session.get(Submission, body["id"])
    assert sub is not None
    assert sub.lang == "cpp17"  # old "cpp" of the task is C++ 17
    assert sub.source.startswith("// решение")


@pytest.mark.parametrize(
    "payload",
    [
        {"json": {"lang": "python", "source": "print(1)"}},
        {"files": {"file": ("solve.py", b"print(1)")}},
        {"files": {"file": ("notes.txt", b"print(1)")}},
    ],
)
def test_language_not_allowed_422(
    client: TestClient, session: Session, world: World, payload: dict
) -> None:
    login(client, world.student)
    r = client.post(f"/api/tasks/{world.second.id}/submissions", **payload)
    assert r.status_code == 422
    assert "C++" in r.json()["detail"]
    assert session.scalars(select(Submission)).all() == []


class OnlyPython:
    """A sandbox without C++: the task was saved for another one."""

    def languages(self) -> list[str]:
        return ["python312"]


def test_variant_the_sandbox_lacks_422(
    client: TestClient, session: Session, world: World
) -> None:
    client.app.dependency_overrides[student.sandbox_dep] = OnlyPython  # type: ignore[attr-defined]
    login(client, world.student)
    r = client.post(
        f"/api/tasks/{world.task.id}/submissions",
        json={"lang": "cpp", "source": "int main(){}"},
    )
    assert r.status_code == 422
    assert "C++17" in r.json()["detail"] and "не проверяется" in r.json()["detail"]
    assert "Можно: Python 3.12" in r.json()["detail"]
    assert session.scalars(select(Submission)).all() == []
    ok = client.post(
        f"/api/tasks/{world.task.id}/submissions",
        json={"lang": "python", "source": "print(1)"},
    )
    assert ok.status_code == 201


def test_file_too_large_413(client: TestClient, session: Session, world: World) -> None:
    login(client, world.student)
    code, _ = submit_file(client, world.task, "big.py", b"#" * (256 * 1024 + 1))
    assert code == 413
    r = client.post(
        f"/api/tasks/{world.task.id}/submissions",
        json={"lang": "python", "source": "#" * (256 * 1024 + 1)},
    )
    assert r.status_code == 413
    assert session.scalars(select(Submission)).all() == []


def test_late_flag_after_deadline(
    client: TestClient, session: Session, world: World
) -> None:
    settings = GroupSettings(
        practice_id=world.practice.id,
        group_id=world.group.id,
        deadline=datetime.now(UTC) + timedelta(days=1),
    )
    session.add(settings)
    session.commit()
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    code = {"lang": "python", "source": "print(1)"}
    assert client.post(url, json=code).status_code == 201
    settings.deadline = datetime.now(UTC) - timedelta(minutes=1)
    session.commit()
    other = {"lang": "python", "source": "print(2)"}
    assert client.post(url, json=other).status_code == 201
    history = client.get(url).json()["submissions"]
    assert [s["late"] for s in history] == [True, False]  # newest first


def test_no_verdicts_before_publish(
    client: TestClient, session: Session, world: World
) -> None:
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    sub_id = client.post(url, json={"lang": "python", "source": "print(3)"}).json()[
        "id"
    ]
    for t in world.task.tests:
        session.add(TestRun(submission_id=sub_id, test_id=t.id, verdict="OK"))
    session.get(Submission, sub_id).status = "judged"  # type: ignore[union-attr]
    # a prelim score exists but is not published yet
    session.add(
        Grade(
            user_id=world.student.id,
            practice_id=world.practice.id,
            task_scores={str(world.task.id): 5.0},
            prelim_score=5.0,
        )
    )
    session.commit()
    body = client.get(url).json()
    assert body["score"] is None
    [item] = body["submissions"]
    assert item["status_text"] == WAITING
    assert item["verdicts"] is None
    practice = client.get(f"/api/practices/{world.practice.id}").json()
    assert practice["published"] is None
    assert practice["progress"] == {"solved": 0, "total": 2}


def test_verdicts_after_publish(
    client: TestClient, session: Session, world: World
) -> None:
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    judged = client.post(url, json={"lang": "python", "source": "print(3)"}).json()
    first, second = world.task.tests
    session.add_all(
        [
            TestRun(submission_id=judged["id"], test_id=second.id, verdict="WA"),
            TestRun(submission_id=judged["id"], test_id=first.id, verdict="OK"),
        ]
    )
    publish(session, world, 5.0, "Хорошо")
    pending = client.post(url, json={"lang": "python", "source": "print(4)"}).json()
    body = client.get(url).json()
    assert body["score"] == 5.0
    new, old = body["submissions"]
    assert new["id"] == pending["id"]
    assert new["verdicts"] is None and new["status_text"] == WAITING
    assert old["verdicts"] == ["OK", "WA"]
    assert old["status_text"] == "Проверено"
    practice = client.get(f"/api/practices/{world.practice.id}").json()
    published = practice["published"]
    assert (published["score"], published["comment"]) == (5.0, "Хорошо")
    # the comment is dated: a newer submission is not in it
    grade = session.scalars(
        select(Grade).where(Grade.user_id == world.student.id)
    ).one()
    assert published["at"] == grade.published_at.isoformat().replace("+00:00", "Z")
    assert practice["progress"] == {"solved": 1, "total": 2}
    assert [t["solved"] for t in practice["tasks"]] == [True, False]


def test_student_sees_only_the_published_snapshot(
    client: TestClient, session: Session, world: World
) -> None:
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    sub_id = client.post(url, json={"lang": "python", "source": "x"}).json()["id"]
    runs = [
        TestRun(submission_id=sub_id, test_id=t.id, verdict="OK")
        for t in world.task.tests
    ]
    session.add_all(runs)
    grade = publish(session, world, 5.0, "Хорошо")
    assert grade.published_score == 5.0 and grade.published_at is not None
    # after publication a rerun rewrites scores and verdicts, the teacher drafts
    grade.task_scores = {str(world.task.id): 0.0}
    grade.final_score = 1.0
    grade.final_comment = "черновик"
    for run in runs:
        run.verdict = "WA"
    session.commit()

    body = client.get(url).json()
    assert body["score"] == 5.0
    assert body["submissions"][0]["verdicts"] == ["OK", "OK"]
    practice = client.get(f"/api/practices/{world.practice.id}").json()
    assert {k: practice["published"][k] for k in ("score", "comment")} == {
        "score": 5.0,
        "comment": "Хорошо",
    }


def test_student_never_sees_the_style_note(
    client: TestClient, session: Session, world: World
) -> None:
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    work = {"lang": "python", "source": "x"}
    sub_id = client.post(url, json=work).json()["id"]
    reason = {"title": "Почерк", "usual": "короткие", "now": "длинные"}
    style = {"state": "changed", "works": 4, "reasons": [reason]}
    session.add(
        Analysis(submission_id=sub_id, style=style, style_features={"names": ["abc"]})
    )
    publish(session, world, 5.0, "Хорошо")  # commits; the most a student is ever shown
    # every reading route of the student, one added later included
    paths = [r.path for r in student.router.routes if "GET" in r.methods]
    assert len(paths) >= 3
    ids = {"practice_id": world.practice.id, "task_id": world.task.id}
    answers = [client.get(path.format(**ids)) for path in paths]
    answers.append(client.post(url, json=work))  # the same work again
    for r in answers:
        assert r.status_code in (200, 201), r.url
        for word in ("style", "Почерк", "changed", "abc"):
            assert word not in r.text


def test_snapshot_takes_final_over_prelim(session: Session, world: World) -> None:
    grade = Grade(
        user_id=world.student.id,
        practice_id=world.practice.id,
        task_scores={str(world.task.id): 3.0},
        prelim_score=3.0,
        prelim_comment="авто",
        final_score=4.0,
    )
    session.add(grade)
    session.flush()
    snapshot_for_publish(session, grade)
    assert grade.published_score == 4.0
    assert grade.published_comment == "авто"
    assert grade.published_details == {
        str(world.task.id): {"score": 3.0, "submission_id": None, "verdicts": []},
        str(world.second.id): {"score": None, "submission_id": None, "verdicts": []},
    }


def test_older_submission_after_publish_is_not_counted(
    client: TestClient, session: Session, world: World
) -> None:
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    old = client.post(url, json={"lang": "python", "source": "a"}).json()
    new = client.post(url, json={"lang": "python", "source": "b"}).json()
    session.add_all(
        TestRun(submission_id=new["id"], test_id=t.id, verdict="OK")
        for t in world.task.tests
    )
    publish(session, world, 5.0, "")
    items = client.get(url).json()["submissions"]
    assert [(i["id"], i["status_text"]) for i in items] == [
        (new["id"], "Проверено"),
        (old["id"], "Не засчитывается: есть более поздняя отправка"),
    ]


def test_late_submission_after_publish_is_not_counted(
    client: TestClient, session: Session, world: World
) -> None:
    settings = GroupSettings(
        practice_id=world.practice.id,
        group_id=world.group.id,
        deadline=datetime.now(UTC) + timedelta(days=1),
    )
    session.add(settings)
    session.commit()
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    on_time = client.post(url, json={"lang": "python", "source": "a"}).json()
    settings.deadline = datetime.now(UTC)
    session.commit()
    late = client.post(url, json={"lang": "python", "source": "b"}).json()
    session.add_all(
        TestRun(submission_id=on_time["id"], test_id=t.id, verdict="OK")
        for t in world.task.tests
    )
    publish(session, world, 5.0, "")
    items = client.get(url).json()["submissions"]
    assert [(i["id"], i["status_text"]) for i in items] == [
        (late["id"], "Не засчитывается: сдано после дедлайна"),
        (on_time["id"], "Проверено"),
    ]


def test_task_hides_tests_and_reference(client: TestClient, world: World) -> None:
    login(client, world.student)
    body = client.get(f"/api/tasks/{world.task.id}").json()
    assert body["title"] == "Сумма"
    assert body["languages"] == ["python312", "cpp17"]
    assert body["variants"] == [
        {"key": "python312", "name": "Python 3.12.3", "base": "python"},
        {"key": "cpp17", "name": "C++17, GCC 14.2", "base": "cpp"},
    ]
    assert body["examples"] == [{"input": "1 2", "output": "3"}]
    assert body["time_limit_ms"] == 1000
    text = json.dumps(body, ensure_ascii=False)
    assert "0 0" not in text and "sum(map" not in text


def test_history_shows_only_own_submissions(client: TestClient, world: World) -> None:
    url = f"/api/tasks/{world.task.id}/submissions"
    login(client, world.other)
    client.post(url, json={"lang": "python", "source": "print('other')"})
    login(client, world.student)
    mine = client.post(url, json={"lang": "python", "source": "print(1)"}).json()
    assert [s["id"] for s in client.get(url).json()["submissions"]] == [mine["id"]]
    # the variant by name with its version, not the raw key
    assert client.get(url).json()["submissions"][0]["lang_name"] == "Python 3.12.3"


def test_other_course_student_403(client: TestClient, world: World) -> None:
    login(client, world.outsider)
    assert client.get(f"/api/practices/{world.practice.id}").status_code == 403
    assert client.get(f"/api/tasks/{world.task.id}").status_code == 403
    r = client.post(
        f"/api/tasks/{world.task.id}/submissions",
        json={"lang": "python", "source": "print(1)"},
    )
    assert r.status_code == 403
    assert client.get(f"/api/tasks/{world.task.id}/submissions").status_code == 403


def test_course_teacher_sees_practice(client: TestClient, world: World) -> None:
    login(client, world.teacher)
    r = client.get(f"/api/practices/{world.practice.id}")
    assert r.status_code == 200
    assert [t["title"] for t in r.json()["tasks"]] == ["Сумма", "Только C++"]


def test_missing_ids_404(client: TestClient, world: World) -> None:
    login(client, world.student)
    assert client.get("/api/practices/999").status_code == 404
    assert client.get("/api/tasks/999").status_code == 404


def test_anonymous_upload_is_not_parsed(client: TestClient, world: World) -> None:
    nb = json.dumps({"cells": [{"cell_type": "code", "source": "%x\nprint(1)"}]})
    with mock.patch.object(
        student, "notebook_to_script", wraps=student.notebook_to_script
    ) as spy:
        status, _ = submit_file(client, world.task, "a.ipynb", nb.encode())
    assert status == 401
    assert spy.call_count == 0


def test_json_source_drops_nul(
    client: TestClient, session: Session, world: World
) -> None:
    login(client, world.student)
    r = client.post(
        f"/api/tasks/{world.task.id}/submissions",
        json={"lang": "python", "source": "print(1)\u0000"},
    )
    assert r.status_code == 201
    assert session.get(Submission, r.json()["id"]).source == "print(1)"  # type: ignore[union-attr]


def test_deeply_nested_notebook_422(client: TestClient, world: World) -> None:
    login(client, world.student)
    status, body = submit_file(client, world.task, "a.ipynb", b"[" * 200_000)
    assert status == 422
    assert body["detail"] == "Не удалось прочитать ноутбук"


def test_student_without_group_enters_by_lti_link(
    client: TestClient, session: Session, world: World
) -> None:
    session.execute(delete(Membership).where(Membership.user_id == world.student.id))
    session.add(
        GroupSettings(
            practice_id=world.practice.id,
            group_id=world.group.id,
            deadline=datetime.now(UTC) - timedelta(days=1),
        )
    )
    session.commit()
    login(client, world.student)
    assert client.get(f"/api/practices/{world.practice.id}").status_code == 403

    session.add(
        CourseStudent(user_id=world.student.id, course_id=world.group.course_id)
    )
    session.commit()
    assert client.get(f"/api/practices/{world.practice.id}").status_code == 200
    r = client.post(
        f"/api/tasks/{world.task.id}/submissions",
        json={"lang": "python", "source": "print(1)"},
    )
    assert r.status_code == 201
    assert session.get(Submission, r.json()["id"]).late is False  # type: ignore[union-attr]


def test_practice_shows_course_deadline_and_submitted_tasks(
    client: TestClient, session: Session, world: World
) -> None:
    deadline = datetime(2026, 12, 3, 20, 59, tzinfo=UTC)
    session.add(
        GroupSettings(
            practice_id=world.practice.id, group_id=world.group.id, deadline=deadline
        )
    )
    session.commit()
    login(client, world.student)
    client.post(
        f"/api/tasks/{world.task.id}/submissions",
        json={"lang": "python", "source": "print(1)"},
    )
    login(client, world.other)
    client.post(
        f"/api/tasks/{world.second.id}/submissions",
        json={"lang": "cpp", "source": "int main(){}"},
    )
    login(client, world.student)
    body = client.get(f"/api/practices/{world.practice.id}").json()
    assert body["course"] == "Алгоритмы"
    assert datetime.fromisoformat(body["deadline"]) == deadline
    # only own submissions count
    assert [t["submitted"] for t in body["tasks"]] == [True, False]


def test_practice_task_score_only_after_publish(
    client: TestClient, session: Session, world: World
) -> None:
    login(client, world.student)
    client.post(
        f"/api/tasks/{world.task.id}/submissions",
        json={"lang": "python", "source": "print(1)"},
    )
    url = f"/api/practices/{world.practice.id}"
    assert [t["score"] for t in client.get(url).json()["tasks"]] == [None, None]
    publish(session, world, 4.5, "Разберите пустой ввод")
    body = client.get(url).json()
    assert [t["score"] for t in body["tasks"]] == [4.5, None]
    assert [t["solved"] for t in body["tasks"]] == [False, False]
    assert body["published"]["comment"] == "Разберите пустой ввод"


def _only(session: Session, task: Task, *langs: str) -> None:
    task.languages = list(langs)
    session.commit()


@pytest.mark.parametrize(
    ("sent", "stored"),
    [("cpp20", "cpp20"), ("cpp", "cpp20")],  # an old client sends the base
)
def test_submit_takes_variant(
    client: TestClient, session: Session, world: World, sent: str, stored: str
) -> None:
    _only(session, world.second, "cpp20")
    login(client, world.student)
    url = f"/api/tasks/{world.second.id}/submissions"
    r = client.post(url, json={"lang": sent, "source": "int main() {}"})
    assert r.status_code == 201
    assert session.get(Submission, r.json()["id"]).lang == stored  # type: ignore[union-attr]
    assert client.get(url).json()["submissions"][0]["lang"] == stored


def test_variant_not_chosen_by_teacher_422(
    client: TestClient, session: Session, world: World
) -> None:
    login(client, world.student)  # world.second takes old "cpp", that is C++ 17
    r = client.post(
        f"/api/tasks/{world.second.id}/submissions",
        json={"lang": "cpp20", "source": "int main() {}"},
    )
    assert r.status_code == 422
    assert "C++17, GCC 14.2" in r.json()["detail"]
    assert session.scalars(select(Submission)).all() == []


def test_file_goes_as_task_variant_or_the_one_picked(
    client: TestClient, session: Session, world: World
) -> None:
    _only(session, world.second, "cpp17", "cpp20")
    login(client, world.student)
    url = f"/api/tasks/{world.second.id}/submissions"
    by_extension = client.post(url, files={"file": ("a.cpp", b"int main(){}")})
    picked = client.post(
        url, files={"file": ("a.cpp", b"int main(){}")}, data={"lang": "cpp20"}
    )
    wrong = client.post(
        url, files={"file": ("a.py", b"print(1)")}, data={"lang": "cpp20"}
    )
    assert by_extension.status_code == picked.status_code == 201
    subs = [session.get(Submission, r.json()["id"]) for r in (by_extension, picked)]
    assert [s.lang for s in subs if s] == ["cpp17", "cpp20"]
    assert wrong.status_code == 422


def test_old_submission_shows_variant(
    client: TestClient, session: Session, world: World
) -> None:
    session.add(
        Submission(
            user_id=world.student.id, task_id=world.second.id, lang="cpp", source="x"
        )
    )
    session.commit()
    login(client, world.student)
    history = client.get(f"/api/tasks/{world.second.id}/submissions").json()
    assert history["submissions"][0]["lang"] == "cpp17"


# --- statement examples right after a submission -----------------------------


def test_submission_queues_its_examples(
    client: TestClient, session: Session, world: World
) -> None:
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    created = client.post(url, json={"lang": "python", "source": "print(3)"}).json()
    assert created["examples"] == {"state": "queued", "text": "Проверяем примеры…"}
    check = session.get(ExampleCheck, created["id"])
    assert check is not None and check.status == "queued"


@pytest.mark.parametrize(
    "outcome,failed,text",
    [
        ("passed", None, "Примеры пройдены, полная проверка — ночью"),
        ("ce", None, "Не компилируется"),
        ("failed", 1, "Не проходит пример 1"),
        ("unavailable", None, "Проверка примеров недоступна"),
    ],
)
def test_history_tells_how_the_examples_went(
    client: TestClient,
    session: Session,
    world: World,
    outcome: str,
    failed: int | None,
    text: str,
) -> None:
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    created = client.post(url, json={"lang": "python", "source": "print(3)"}).json()
    check = session.get(ExampleCheck, created["id"])
    assert check is not None
    check.status, check.outcome, check.failed_example = "done", outcome, failed
    session.commit()
    [item] = client.get(url).json()["submissions"]
    assert item["examples"] == {"state": outcome, "text": text}
    # the full check is still the nightly one
    assert item["status_text"] == WAITING


def test_replaced_submission_says_nothing_about_examples(
    client: TestClient, world: World
) -> None:
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    client.post(url, json={"lang": "python", "source": "print(1)"})
    client.post(url, json={"lang": "python", "source": "print(3)"})
    new, old = client.get(url).json()["submissions"]
    assert new["examples"]["state"] == "queued" and old["examples"] is None


# --- the same solution again --------------------------------------------------


def _ids(client: TestClient, url: str) -> list[int]:
    return [i["id"] for i in client.get(url).json()["submissions"]]


def test_same_solution_again_is_the_same_submission(
    client: TestClient, world: World
) -> None:
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    body = {"lang": "python", "source": "print(3)\n"}
    first = client.post(url, json=body)
    assert first.status_code == 201 and first.json()["already_sent"] is False

    again = client.post(url, json=body)
    assert again.status_code == 200
    assert again.json() == {**first.json(), "already_sent": True}
    code, by_file = submit_file(client, world.task, "a.py", b"print(3)\n")
    assert code == 200 and by_file["id"] == first.json()["id"]
    assert _ids(client, url) == [first.json()["id"]]


def test_another_text_or_variant_is_a_new_submission(
    client: TestClient, session: Session, world: World
) -> None:
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    _only(session, world.task, "cpp17", "cpp20", "python")
    bodies = [("cpp17", "a"), ("cpp20", "a"), ("cpp17", "a"), ("cpp17", "a ")]
    for lang, source in bodies:
        r = client.post(url, json={"lang": lang, "source": source})
        assert r.status_code == 201, (lang, source)
    assert len(_ids(client, url)) == 4


def test_same_solution_of_another_student_is_theirs(
    client: TestClient, world: World
) -> None:
    url = f"/api/tasks/{world.task.id}/submissions"
    for user in (world.student, world.other):
        login(client, user)
        r = client.post(url, json={"lang": "python", "source": "print(3)"})
        assert r.status_code == 201


def test_same_solution_retries_examples_the_sandbox_missed(
    client: TestClient, session: Session, world: World
) -> None:
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    body = {"lang": "python", "source": "print(3)"}
    check = session.get(ExampleCheck, client.post(url, json=body).json()["id"])
    assert check is not None
    check.status, check.outcome = "done", "unavailable"
    session.commit()
    assert client.post(url, json=body).json()["examples"]["state"] == "queued"
    assert (check.status, check.outcome) == ("queued", None)
    # a finished check is not run again
    check.status, check.outcome = "done", "passed"
    session.commit()
    assert client.post(url, json=body).json()["examples"]["state"] == "passed"


def test_history_names_the_counted_one_before_publish(
    client: TestClient, session: Session, world: World
) -> None:
    settings = GroupSettings(
        practice_id=world.practice.id,
        group_id=world.group.id,
        deadline=datetime.now(UTC) + timedelta(days=1),
    )
    session.add(settings)
    session.commit()
    login(client, world.student)
    url = f"/api/tasks/{world.task.id}/submissions"
    for source in "ab":
        client.post(url, json={"lang": "python", "source": source})
    settings.deadline = datetime.now(UTC)
    session.commit()
    late = client.post(url, json={"lang": "python", "source": "c"}).json()
    assert late["status_text"] == "Не засчитывается: сдано после дедлайна"
    items = client.get(url).json()["submissions"]
    assert [(i["counted"], i["status_text"]) for i in items] == [
        (False, "Не засчитывается: сдано после дедлайна"),
        (True, WAITING),
        (False, "Не засчитывается: есть более поздняя отправка"),
    ]
    # the deadline moved: the rule follows it at once, the stored flag does not matter
    settings.deadline = datetime.now(UTC) + timedelta(days=1)
    session.commit()
    items = client.get(url).json()["submissions"]
    assert [i["counted"] for i in items] == [True, False, False]


def test_submit_locks_the_user_before_reading_the_last_one(
    client: TestClient, session: Session, world: World
) -> None:
    """SQLite has no row locks: what Postgres is asked for, and in what order."""
    login(client, world.student)
    asked: list[str] = []

    @event.listens_for(session, "do_orm_execute")
    def record(state: ORMExecuteState) -> None:
        asked.append(str(state.statement.compile(dialect=postgresql.dialect())))

    body = {"lang": "python", "source": "print(3)"}
    client.post(f"/api/tasks/{world.task.id}/submissions", json=body)
    [lock] = [i for i, sql in enumerate(asked) if "FOR NO KEY UPDATE" in sql]
    read = [i for i, sql in enumerate(asked) if "FROM submissions" in sql]
    assert "FROM users" in asked[lock] and lock < min(read)
