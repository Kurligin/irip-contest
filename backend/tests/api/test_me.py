from pathlib import Path

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.api import me
from app.config import get_settings
from app.db import get_session
from app.main import app, mount_frontend
from app.models import User


@pytest.fixture
def client(session: Session) -> TestClient:
    probe = FastAPI()
    probe.add_middleware(SessionMiddleware, secret_key=get_settings().secret_key)
    probe.include_router(me.router)
    probe.dependency_overrides[get_session] = lambda: session

    @probe.get("/test-login/{user_id}")
    def login(user_id: int, request: Request) -> None:
        request.session["user_id"] = user_id

    return TestClient(probe)


def test_me_is_wired_into_the_app() -> None:
    with TestClient(app) as c:
        assert c.get("/api/me").status_code == 401


def test_me_requires_session(client: TestClient) -> None:
    assert client.get("/api/me").status_code == 401


@pytest.mark.parametrize("teacher, role", [(True, "teacher"), (False, "student")])
def test_me_returns_name_and_role(
    client: TestClient, session: Session, teacher: bool, role: str
) -> None:
    user = User(lti_sub="1", name="Орлова Полина", is_teacher=teacher)
    session.add(user)
    session.commit()
    client.get(f"/test-login/{user.id}")
    assert client.get("/api/me").json() == {"name": "Орлова Полина", "role": role}


def test_frontend_served_without_shadowing_api(tmp_path: Path) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<div id=root>")
    (tmp_path / "assets" / "app.js").write_text("js")
    spa = FastAPI()

    @spa.get("/api/x")
    def api() -> dict[str, int]:
        return {"x": 1}

    mount_frontend(spa, tmp_path)
    c = TestClient(spa)
    assert "id=root" in c.get("/teacher/practice/1/report").text
    assert "id=root" in c.get("/practice/1/task/3").text
    assert c.get("/assets/app.js").text == "js"
    assert c.get("/api/x").json() == {"x": 1}
    assert c.get("/api/missing").status_code == 404
    assert c.get("/lti/missing").status_code == 404
