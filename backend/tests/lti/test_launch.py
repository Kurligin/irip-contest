import os
import stat
import time
from typing import Annotated
from urllib.parse import parse_qs, urlparse

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.api.deps import current_user, require_teacher
from app.config import get_settings
from app.db import get_session
from app.lti import keys
from app.models import Course, Practice, User

from .conftest import (
    CLAIM,
    CLIENT_ID,
    INSTRUCTOR,
    ISSUER,
    LINEITEM,
    PLATFORM_KID,
    claims,
    launch_with,
    start_login,
)


def test_login_redirects_to_platform_auth(client: TestClient) -> None:
    response = client.get(
        "/lti/login",
        params={
            "iss": ISSUER,
            "login_hint": "42",
            "target_link_uri": "http://tool.test/lti/launch",
            "lti_message_hint": "hint",
            "client_id": CLIENT_ID,
        },
        follow_redirects=False,
    )
    assert response.status_code == 302
    location = urlparse(response.headers["location"])
    assert location.geturl().startswith(f"{ISSUER}/mod/lti/auth.php?")
    query = {k: v[0] for k, v in parse_qs(location.query).items()}
    assert query["response_type"] == "id_token"
    assert query["scope"] == "openid"
    assert query["response_mode"] == "form_post"
    assert query["prompt"] == "none"
    assert query["client_id"] == CLIENT_ID
    assert query["redirect_uri"] == "http://tool.test/lti/launch"
    assert query["login_hint"] == "42"
    assert query["lti_message_hint"] == "hint"
    assert query["state"] and query["nonce"]


def test_login_from_unknown_issuer_rejected(client: TestClient) -> None:
    response = client.get(
        "/lti/login",
        params={"iss": "http://evil.test", "login_hint": "1", "target_link_uri": "x"},
        follow_redirects=False,
    )
    assert response.status_code == 400


def test_launch_teacher_redirects_to_teacher_page(
    client: TestClient, session: Session, platform_key: rsa.RSAPrivateKey
) -> None:
    response, _, _ = launch_with(
        client,
        platform_key,
        **{"https://purl.imsglobal.org/spec/lti/claim/roles": [INSTRUCTOR]},
    )
    practice = session.scalars(select(Practice)).one()
    assert response.status_code == 302
    assert response.headers["location"] == f"/teacher/practice/{practice.id}"
    assert session.scalars(select(User)).one().is_teacher is True


def test_launch_student_creates_user_and_practice(
    client: TestClient, session: Session, platform_key: rsa.RSAPrivateKey
) -> None:
    response, _, _ = launch_with(client, platform_key)
    user = session.scalars(select(User)).one()
    course = session.scalars(select(Course)).one()
    practice = session.scalars(select(Practice)).one()
    assert response.status_code == 302
    assert response.headers["location"] == f"/practice/{practice.id}"
    assert (user.lti_sub, user.moodle_user_id, user.name) == ("42", 42, "Ivan Petrov")
    assert user.is_teacher is False
    assert (course.lti_context_id, course.title) == ("5", "Algorithms")
    assert practice.lti_resource_link_id == "11"
    assert practice.title == "Practice 1"
    assert practice.course_id == course.id
    assert practice.lineitem_url == LINEITEM


def test_second_launch_updates_instead_of_duplicating(
    client: TestClient, session: Session, platform_key: rsa.RSAPrivateKey
) -> None:
    launch_with(client, platform_key)
    launch_with(client, platform_key, name="Ivan Sidorov")
    assert session.scalars(select(User.name)).all() == ["Ivan Sidorov"]
    assert len(session.scalars(select(Practice)).all()) == 1


def test_launch_completes_user_created_by_group_sync(
    client: TestClient, session: Session, platform_key: rsa.RSAPrivateKey
) -> None:
    session.add(User(lti_sub=None, moodle_user_id=42, name="Petrov"))
    session.commit()
    launch_with(client, platform_key)
    user = session.scalars(select(User)).one()
    assert (user.lti_sub, user.name) == ("42", "Ivan Petrov")


def test_replayed_nonce_rejected(
    client: TestClient, platform_key: rsa.RSAPrivateKey
) -> None:
    first, token, state = launch_with(client, platform_key)
    assert first.status_code == 302
    client.cookies.set("lti_state", state)  # same browser: only the nonce is reused
    replay = client.post(
        "/lti/launch",
        data={"id_token": token, "state": state},
        follow_redirects=False,
    )
    assert replay.status_code == 401
    assert replay.json()["detail"] == "unknown or used state"


def test_expired_token_rejected(
    client: TestClient, platform_key: rsa.RSAPrivateKey
) -> None:
    past = int(time.time()) - 3600
    response, _, _ = launch_with(client, platform_key, iat=past - 60, exp=past)
    assert response.status_code == 401


def test_wrong_audience_rejected(
    client: TestClient, platform_key: rsa.RSAPrivateKey
) -> None:
    response, _, _ = launch_with(client, platform_key, aud="other-tool")
    assert response.status_code == 401


def test_bad_signature_rejected(client: TestClient) -> None:
    stranger = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    response, _, _ = launch_with(client, stranger)
    assert response.status_code == 401


def test_wrong_deployment_rejected(
    client: TestClient, platform_key: rsa.RSAPrivateKey
) -> None:
    response, _, _ = launch_with(
        client,
        platform_key,
        **{"https://purl.imsglobal.org/spec/lti/claim/deployment_id": "99"},
    )
    assert response.status_code == 401


def test_jwks_publishes_tool_key(client: TestClient) -> None:
    body = client.get("/lti/jwks").json()
    (jwk,) = body["keys"]
    assert jwk["kty"] == "RSA" and jwk["alg"] == "RS256"
    assert jwk["kid"] == keys.tool_kid()
    assert "d" not in jwk


def test_tool_key_generated_once_with_private_mode() -> None:
    path = get_settings().lti_private_key_path
    first = keys.tool_key()
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    keys.tool_key.cache_clear()
    assert keys.tool_key().private_numbers() == first.private_numbers()


def test_launch_session_marks_teacher_course(
    client: TestClient, session: Session, platform_key: rsa.RSAPrivateKey
) -> None:
    launch_with(
        client,
        platform_key,
        **{"https://purl.imsglobal.org/spec/lti/claim/roles": [INSTRUCTOR]},
    )
    course = session.scalars(select(Course)).one()
    user = session.scalars(select(User)).one()
    probe = _probe_app(session)
    probe_client = TestClient(probe, cookies=client.cookies)
    assert probe_client.get(f"/probe/{course.id}").json() == {"user": user.id}
    assert probe_client.get(f"/probe/{course.id + 1}").status_code == 403


def _probe_app(session: Session) -> FastAPI:
    probe = FastAPI()
    probe.add_middleware(SessionMiddleware, secret_key=get_settings().secret_key)
    probe.dependency_overrides[get_session] = lambda: session

    @probe.get("/probe/{course_id}")
    def guarded(
        course_id: int,
        request: Request,
        user: Annotated[User, Depends(current_user)],
    ) -> dict[str, int]:
        require_teacher(request, user, course_id)
        return {"user": user.id}

    @probe.get("/login/{user_id}")
    def login(user_id: int, request: Request) -> None:
        request.session["user_id"] = user_id

    return probe


def test_current_user_requires_session(session: Session) -> None:
    probe = TestClient(_probe_app(session))
    assert probe.get("/probe/1").status_code == 401
    probe.get("/login/999")
    assert probe.get("/probe/1").status_code == 401


def test_student_is_not_teacher(session: Session) -> None:
    user = User(lti_sub="7", name="S")
    session.add(user)
    session.commit()
    probe = TestClient(_probe_app(session))
    probe.get(f"/login/{user.id}")
    assert probe.get("/probe/1").status_code == 403


def test_launch_without_state_cookie_rejected(
    client: TestClient, platform_key: rsa.RSAPrivateKey
) -> None:
    state, nonce = start_login(client)
    client.cookies.clear()
    token = jwt.encode(
        claims(nonce), platform_key, algorithm="RS256", headers={"kid": PLATFORM_KID}
    )
    response = client.post(
        "/lti/launch",
        data={"id_token": token, "state": state},
        follow_redirects=False,
    )
    assert response.status_code == 401


def test_other_user_in_same_browser_does_not_inherit_teacher_courses(
    client: TestClient, session: Session, platform_key: rsa.RSAPrivateKey
) -> None:
    launch_with(client, platform_key, **{CLAIM + "roles": [INSTRUCTOR]})
    first_course = session.scalars(select(Course)).one()
    launch_with(
        client,
        platform_key,
        sub="43",
        **{
            CLAIM + "roles": [INSTRUCTOR],
            CLAIM + "context": {"id": "6", "title": "Other"},
            CLAIM + "resource_link": {"id": "12", "title": "P"},
        },
    )
    probe_client = TestClient(_probe_app(session), cookies=client.cookies)
    assert probe_client.get(f"/probe/{first_course.id}").status_code == 403
