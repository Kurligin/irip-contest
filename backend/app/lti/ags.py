import time
import uuid
from datetime import UTC, datetime

import httpx
import jwt

from app.config import get_settings
from app.lti import keys
from app.models import Practice, User

SCORE_SCOPE = "https://purl.imsglobal.org/spec/lti-ags/scope/score"
JWT_BEARER = "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"


def _access_token(client: httpx.Client) -> str:
    settings = get_settings()
    now = int(time.time())
    assertion = jwt.encode(
        {
            "iss": settings.lti_client_id,
            "sub": settings.lti_client_id,
            "aud": settings.lti_token_url,
            "iat": now,
            "exp": now + 300,
            "jti": uuid.uuid4().hex,
        },
        keys.tool_key(),
        algorithm="RS256",
        headers={"kid": keys.tool_kid()},
    )
    response = client.post(
        settings.lti_token_url,
        data={
            "grant_type": "client_credentials",
            "client_assertion_type": JWT_BEARER,
            "client_assertion": assertion,
            "scope": SCORE_SCOPE,
        },
    )
    response.raise_for_status()
    return str(response.json()["access_token"])


def publish_score(
    practice: Practice, user: User, score: float, max_score: float, comment: str
) -> None:
    """Send one score to the Moodle gradebook through LTI AGS."""
    if not practice.lineitem_url or not user.lti_sub:
        raise ValueError("practice has no lineitem or user never launched via LTI")
    lineitem = httpx.URL(practice.lineitem_url)
    # Moodle lineitems carry ?type_id=..., so /scores goes into the path, not the end
    scores_url = lineitem.copy_with(path=lineitem.path.rstrip("/") + "/scores")
    # shortcut: a fresh token per score; cache it by expires_in if batches get slow
    with httpx.Client(timeout=10) as client:
        token = _access_token(client)
        response = client.post(
            scores_url,
            json={
                "userId": user.lti_sub,
                "scoreGiven": score,
                "scoreMaximum": max_score,
                "comment": comment,
                "timestamp": datetime.now(UTC).isoformat(),
                "activityProgress": "Completed",
                "gradingProgress": "FullyGraded",
            },
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/vnd.ims.lis.v1.score+json",
            },
        )
        response.raise_for_status()
