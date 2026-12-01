from collections.abc import Iterator

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.api import languages
from app.config import get_settings
from app.db import get_session
from app.main import app
from app.models import User
from app.sandbox.versions import clear_cache


class FakeSandbox:
    name = "fake"

    def __init__(self, versions: dict[str, str]) -> None:
        self.reply = versions

    async def versions(self) -> dict[str, str]:
        return self.reply


@pytest.fixture(autouse=True)
def fresh_cache() -> Iterator[None]:
    clear_cache()
    yield
    clear_cache()


def client_with(session: Session, sandbox: FakeSandbox) -> TestClient:
    probe = FastAPI()
    probe.add_middleware(SessionMiddleware, secret_key=get_settings().secret_key)
    probe.include_router(languages.router)
    probe.dependency_overrides[get_session] = lambda: session
    probe.dependency_overrides[languages.sandbox_dep] = lambda: sandbox

    @probe.get("/test-login/{user_id}")
    def login(user_id: int, request: Request) -> None:
        request.session["user_id"] = user_id

    return TestClient(probe)


def logged_in(session: Session, sandbox: FakeSandbox) -> TestClient:
    user = User(lti_sub="1", name="Орлова Полина", is_teacher=False)
    session.add(user)
    session.commit()
    client = client_with(session, sandbox)
    client.get(f"/test-login/{user.id}")
    return client


def test_wired_into_app() -> None:
    with TestClient(app) as c:
        assert c.get("/api/languages").status_code == 401


def test_requires_session(session: Session) -> None:
    client = client_with(session, FakeSandbox({"python": "Python (3.8.1)"}))
    assert client.get("/api/languages").status_code == 401


def test_returns_variants_the_sandbox_has(session: Session) -> None:
    sandbox = FakeSandbox(
        {"cpp17": "C++ 17 (GCC 9.2.0)", "cpp20": "C++ 20 (GCC 9.2.0)"}
    )
    response = logged_in(session, sandbox).get("/api/languages")
    assert response.status_code == 200
    assert response.json() == {
        "cpp17": "C++ 17 (GCC 9.2.0)",
        "cpp20": "C++ 20 (GCC 9.2.0)",
    }


def test_sandbox_down_gives_our_table(session: Session) -> None:
    response = logged_in(session, FakeSandbox({})).get("/api/languages")
    assert response.status_code == 200
    body = response.json()
    assert list(body) == [
        "c",
        "cpp17",
        "cpp20",
        "cpp23",
        "python312",
        "python313",
        "go",
        "rust",
        "java",
    ]
    assert body["cpp20"] == "C++ 20 (GCC 14.2.0)"
    assert body["python312"] == "Python 3.12 (3.12.3)"
