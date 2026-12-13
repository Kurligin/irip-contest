import os
import stat
import time
from typing import Annotated
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
import respx
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app.api.deps import current_user, require_teacher
from app.config import Settings, get_settings
from app.db import get_session
from app.lti import keys, launch
from app.main import app
from app.models import Course, CourseStudent, CourseTeacher, Practice, User

from .conftest import (
    CLAIM,
    CLIENT_ID,
    INSTRUCTOR,
    ISSUER,
    LEARNER,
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


def test_launch_name_surname_first(
    client: TestClient, session: Session, platform_key: rsa.RSAPrivateKey
) -> None:
    launch_with(client, platform_key, given_name="Мария", family_name="Новикова")
    assert session.scalars(select(User)).one().name == "Новикова Мария"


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
    client.cookies.set(
        f"lti_state_{state}", state
    )  # same browser: only the nonce is reused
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


@pytest.mark.skipif(os.name == "nt", reason="Windows has no 0600 file mode")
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
        user: Annotated[User, Depends(current_user)],
        db: Annotated[Session, Depends(get_session)],
    ) -> dict[str, int]:
        require_teacher(user, course_id, db)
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


def _token(key: rsa.RSAPrivateKey, nonce: str, **overrides: object) -> str:
    return jwt.encode(
        claims(nonce, **overrides),
        key,
        algorithm="RS256",
        headers={"kid": PLATFORM_KID},
    )


def _post_launch(client: TestClient, token: str, state: str) -> httpx.Response:
    return client.post(
        "/lti/launch",
        data={"id_token": token, "state": state},
        follow_redirects=False,
    )


# 1. clock skew between Moodle and the tool


def test_iat_slightly_in_future_accepted(
    client: TestClient, platform_key: rsa.RSAPrivateKey
) -> None:
    now = int(time.time())
    response, _, _ = launch_with(client, platform_key, iat=now + 5, exp=now + 65)
    assert response.status_code == 302


def test_exp_beyond_leeway_rejected(
    client: TestClient, platform_key: rsa.RSAPrivateKey
) -> None:
    now = int(time.time())
    response, _, _ = launch_with(client, platform_key, iat=now - 120, exp=now - 60)
    assert response.status_code == 401


# 2. teacher rights live in CourseTeacher, per course


def _course_launch(
    client: TestClient, key: rsa.RSAPrivateKey, ctx: str, role: str
) -> None:
    response, _, _ = launch_with(
        client,
        key,
        **{
            CLAIM + "roles": [role],
            CLAIM + "context": {"id": ctx, "title": f"Course {ctx}"},
            CLAIM + "resource_link": {"id": f"rl-{ctx}", "title": "P"},
        },
    )
    assert response.status_code == 302


def _course_id(session: Session, ctx: str) -> int:
    return session.scalars(select(Course.id).where(Course.lti_context_id == ctx)).one()


def test_teacher_of_two_courses_keeps_both(
    client: TestClient, session: Session, platform_key: rsa.RSAPrivateKey
) -> None:
    _course_launch(client, platform_key, "A", INSTRUCTOR)
    _course_launch(client, platform_key, "B", INSTRUCTOR)
    probe = TestClient(_probe_app(session), cookies=client.cookies)
    assert probe.get(f"/probe/{_course_id(session, 'A')}").status_code == 200
    assert probe.get(f"/probe/{_course_id(session, 'B')}").status_code == 200


def test_student_launch_elsewhere_keeps_teacher_rights(
    client: TestClient, session: Session, platform_key: rsa.RSAPrivateKey
) -> None:
    _course_launch(client, platform_key, "A", INSTRUCTOR)
    _course_launch(client, platform_key, "C", LEARNER)
    probe = TestClient(_probe_app(session), cookies=client.cookies)
    assert probe.get(f"/probe/{_course_id(session, 'A')}").status_code == 200
    assert probe.get(f"/probe/{_course_id(session, 'C')}").status_code == 403


def test_student_launch_in_same_course_revokes_rights(
    client: TestClient, session: Session, platform_key: rsa.RSAPrivateKey
) -> None:
    _course_launch(client, platform_key, "A", INSTRUCTOR)
    assert len(session.scalars(select(CourseTeacher)).all()) == 1
    _course_launch(client, platform_key, "A", LEARNER)
    assert session.scalars(select(CourseTeacher)).all() == []
    probe = TestClient(_probe_app(session), cookies=client.cookies)
    assert probe.get(f"/probe/{_course_id(session, 'A')}").status_code == 403


def test_student_launch_links_student_to_course(
    client: TestClient, session: Session, platform_key: rsa.RSAPrivateKey
) -> None:
    _course_launch(client, platform_key, "A", LEARNER)
    _course_launch(client, platform_key, "A", LEARNER)
    [link] = session.scalars(select(CourseStudent)).all()
    assert link.course_id == _course_id(session, "A")


def test_session_has_no_teacher_courses(
    client: TestClient, platform_key: rsa.RSAPrivateKey
) -> None:
    captured: dict[str, object] = {}

    @app.get("/lti/_session_probe")
    def session_probe(request: Request) -> None:
        captured.update(request.session)

    try:
        _course_launch(client, platform_key, "A", INSTRUCTOR)
        client.get("/lti/_session_probe")
    finally:
        app.router.routes.pop()
    assert "teacher_courses" not in captured and "user_id" in captured


# 3. one state cookie per login, so parallel logins do not clash


def test_parallel_logins_both_launch(
    client: TestClient, platform_key: rsa.RSAPrivateKey
) -> None:
    first_state, first_nonce = start_login(client)
    second_state, second_nonce = start_login(client)
    first = _post_launch(client, _token(platform_key, first_nonce), first_state)
    second = _post_launch(client, _token(platform_key, second_nonce), second_state)
    assert (first.status_code, second.status_code) == (302, 302)
    assert f"lti_state_{first_state}" not in client.cookies


# 4. malformed input and platform outages are not 500


def test_non_ascii_state_is_400(client: TestClient) -> None:
    response = client.post(
        "/lti/launch",
        content=b"id_token=x&state=%D0%B6",
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "malformed state"


def test_non_utf8_body_is_400(client: TestClient) -> None:
    response = client.post(
        "/lti/login",
        content=b"iss=\xff\xfe",
        headers={"content-type": "application/x-www-form-urlencoded"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "request body is not UTF-8"


@pytest.mark.parametrize(
    "outage",
    [
        httpx.Response(500),
        httpx.Response(200, content=b"not json"),
        httpx.ConnectError("down"),
    ],
)
def test_jwks_outage_is_502_and_keeps_state(
    client: TestClient,
    platform: respx.MockRouter,
    platform_key: rsa.RSAPrivateKey,
    outage: httpx.Response | Exception,
) -> None:
    state, nonce = start_login(client)
    token = _token(platform_key, nonce)
    route = platform.routes[0]
    good = route.return_value
    route.side_effect = outage if isinstance(outage, Exception) else None
    route.return_value = None if isinstance(outage, Exception) else outage
    response = _post_launch(client, token, state)
    assert response.status_code == 502
    assert response.json()["detail"] == "platform JWKS unavailable"
    route.side_effect, route.return_value = None, good
    assert _post_launch(client, token, state).status_code == 302


# 5. bounded pending logins


def test_login_over_pending_limit_is_429(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(launch, "PENDING_MAX", 2)
    start_login(client)
    start_login(client)
    response = client.post(
        "/lti/login",
        data={"iss": ISSUER, "login_hint": "42", "target_link_uri": "x"},
        follow_redirects=False,
    )
    assert response.status_code == 429


def test_full_pending_drops_expired_before_429(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(launch, "PENDING_MAX", 2)
    launch.pending.update(old1=("n", 0.0), old2=("n", 0.0))
    start_login(client)
    assert "old1" not in launch.pending


def test_expired_cleanup_is_throttled(client: TestClient) -> None:
    start_login(client)  # first login cleans and schedules the next sweep
    launch.pending["old"] = ("n", 0.0)
    start_login(client)
    assert "old" in launch.pending


# 6. session cookie Secure flag comes from settings


def test_session_cookie_secure_follows_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert Settings().cookie_secure is False
    monkeypatch.setenv("COOKIE_SECURE", "true")
    assert Settings().cookie_secure is True
    (middleware,) = [m for m in app.user_middleware if m.cls is SessionMiddleware]
    assert middleware.kwargs["https_only"] is get_settings().cookie_secure


# 7. a page opened outside Moodle goes back to Moodle

MOODLE = "https://sdo.test"


def _open(client: TestClient, practice: object, query: str = "") -> httpx.Response:
    return client.get(f"/lti/open/{practice}{query}", follow_redirects=False)


def test_open_forgets_the_session_and_goes_to_the_activity(
    client: TestClient,
    session: Session,
    platform_key: rsa.RSAPrivateKey,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "moodle_url", MOODLE + "/")
    launch_with(client, platform_key, **{CLAIM + "roles": [INSTRUCTOR]})
    practice = session.scalars(select(Practice)).one()
    assert client.get("/api/me").json()["role"] == "teacher"

    response = _open(client, practice.id, "?l=99&next=https://evil.test")

    assert response.status_code == 302
    # 11 is resource_link.id of the launch
    assert response.headers["location"] == f"{MOODLE}/mod/lti/view.php?l=11&forceview=1"
    assert client.get("/api/me").status_code == 401


@pytest.mark.parametrize("practice", ["999", "abc", "9" * 30, "-1"])
def test_open_unknown_practice_goes_to_my_courses(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, practice: str
) -> None:
    monkeypatch.setattr(get_settings(), "moodle_url", MOODLE)
    response = _open(client, practice)
    assert response.status_code == 302
    assert response.headers["location"] == f"{MOODLE}/my/"


def test_open_without_moodle_url_is_a_text_not_a_loop(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "moodle_url", "")
    response = _open(client, 1)
    assert response.status_code == 503 and "location" not in response.headers
    assert "Откройте практику из курса в СДО" in response.text


def test_session_lives_12_hours(
    client: TestClient, platform_key: rsa.RSAPrivateKey
) -> None:
    response, _, _ = launch_with(client, platform_key)
    cookies = response.headers.get_list("set-cookie")
    assert any(c.startswith("session=") and "Max-Age=43200" in c for c in cookies)


def test_failed_launch_is_a_text_for_a_person(
    client: TestClient, platform: respx.MockRouter, platform_key: rsa.RSAPrivateKey
) -> None:
    html = {"Accept": "text/html"}
    stale = client.post("/lti/launch", data={"state": "x"}, headers=html)
    assert stale.status_code == 401
    assert "Практика не открылась, обновите страницу" in stale.text
    state, nonce = start_login(client)
    platform.routes[0].side_effect = httpx.ConnectError("down")
    down = client.post(
        "/lti/launch",
        data={"id_token": _token(platform_key, nonce), "state": state},
        headers=html,
    )
    assert down.status_code == 502
    assert "СДО не отвечает, обновите страницу" in down.text
    assert "JWKS" not in down.text
