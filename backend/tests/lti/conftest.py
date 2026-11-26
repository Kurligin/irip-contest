from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
import respx
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jwt.algorithms import RSAAlgorithm
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.lti import keys, launch
from app.main import app

ISSUER = "http://moodle.test"
CLIENT_ID = "tool-client"
DEPLOYMENT_ID = "1"
PLATFORM_KID = "platform-key"
CLAIM = "https://purl.imsglobal.org/spec/lti/claim/"
AGS_CLAIM = "https://purl.imsglobal.org/spec/lti-ags/claim/endpoint"
INSTRUCTOR = "http://purl.imsglobal.org/vocab/lis/v2/membership#Instructor"
LEARNER = "http://purl.imsglobal.org/vocab/lis/v2/membership#Learner"
LINEITEM = f"{ISSUER}/mod/lti/services.php/2/lineitems/7/lineitem?type_id=1"


@pytest.fixture(scope="session")
def platform_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(autouse=True)
def lti_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    for name, value in {
        "lti_issuer": ISSUER,
        "lti_client_id": CLIENT_ID,
        "lti_deployment_id": DEPLOYMENT_ID,
        "lti_auth_url": f"{ISSUER}/mod/lti/auth.php",
        "lti_token_url": f"{ISSUER}/mod/lti/token.php",
        "lti_jwks_url": f"{ISSUER}/mod/lti/certs.php",
        "lti_private_key_path": str(tmp_path / "tool.pem"),
    }.items():
        monkeypatch.setattr(settings, name, value)
    keys.tool_key.cache_clear()
    keys.reset_platform_jwks()
    launch.pending.clear()


@pytest.fixture
def platform(
    platform_key: rsa.RSAPrivateKey,
) -> Iterator[respx.MockRouter]:
    jwk = RSAAlgorithm.to_jwk(platform_key.public_key(), as_dict=True)
    jwk.update(kid=PLATFORM_KID, alg="RS256", use="sig")
    with respx.mock(assert_all_called=False) as mock:
        mock.get(f"{ISSUER}/mod/lti/certs.php").respond(json={"keys": [jwk]})
        yield mock


@pytest.fixture
def client(session: Session, platform: respx.MockRouter) -> Iterator[TestClient]:
    app.dependency_overrides[get_session] = lambda: session
    yield TestClient(app)
    app.dependency_overrides.clear()


def claims(nonce: str, **overrides: Any) -> dict[str, Any]:
    now = int(__import__("time").time())
    base: dict[str, Any] = {
        "iss": ISSUER,
        "aud": CLIENT_ID,
        "sub": "42",
        "iat": now,
        "exp": now + 60,
        "nonce": nonce,
        "name": "Ivan Petrov",
        CLAIM + "message_type": "LtiResourceLinkRequest",
        CLAIM + "version": "1.3.0",
        CLAIM + "deployment_id": DEPLOYMENT_ID,
        CLAIM + "roles": [LEARNER],
        CLAIM + "context": {"id": "5", "title": "Algorithms"},
        CLAIM + "resource_link": {"id": "11", "title": "Practice 1"},
        AGS_CLAIM: {"lineitem": LINEITEM, "scope": []},
    }
    base.update(overrides)
    return base


def start_login(client: TestClient) -> tuple[str, str]:
    response = client.post(
        "/lti/login",
        data={
            "iss": ISSUER,
            "login_hint": "42",
            "target_link_uri": "http://tool.test/lti/launch",
            "lti_message_hint": "{}",
            "client_id": CLIENT_ID,
        },
        follow_redirects=False,
    )
    assert response.status_code == 302
    query = parse_qs(urlparse(response.headers["location"]).query)
    return query["state"][0], query["nonce"][0]


def launch_with(
    client: TestClient,
    key: rsa.RSAPrivateKey,
    **overrides: Any,
) -> tuple[httpx.Response, str, str]:
    state, nonce = start_login(client)
    token = jwt.encode(
        claims(nonce, **overrides),
        key,
        algorithm="RS256",
        headers={"kid": PLATFORM_KID},
    )
    response = client.post(
        "/lti/launch",
        data={"id_token": token, "state": state},
        follow_redirects=False,
    )
    return response, token, state
