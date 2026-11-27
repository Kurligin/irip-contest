import json
from urllib.parse import parse_qs

import jwt
import pytest
import respx
from sqlalchemy.orm import Session

from app.lti import keys
from app.lti.ags import SCORE_SCOPE, TIMEOUT_S, access_token, publish_score
from app.models import Course, Practice, User

from .conftest import CLIENT_ID, ISSUER, LINEITEM

SCORES = f"{ISSUER}/mod/lti/services.php/2/lineitems/7/lineitem/scores?type_id=1"


def _practice_and_user(session: Session) -> tuple[Practice, User]:
    course = Course(lti_context_id="5")
    practice = Practice(course=course, lti_resource_link_id="11", lineitem_url=LINEITEM)
    user = User(lti_sub="42", name="Ivan")
    session.add_all([practice, user])
    session.commit()
    return practice, user


def test_publish_score_payload(session: Session) -> None:
    practice, user = _practice_and_user(session)
    with respx.mock(assert_all_called=True) as mock:
        token_route = mock.post(f"{ISSUER}/mod/lti/token.php").respond(
            json={"access_token": "tok", "token_type": "Bearer", "expires_in": 3600}
        )
        scores_route = mock.post(SCORES).respond(204)
        publish_score(practice, user, 7.5, 10, "2 of 3 tasks", token=access_token())

    form = {
        k: v[0]
        for k, v in parse_qs(token_route.calls[0].request.content.decode()).items()
    }
    assert form["grant_type"] == "client_credentials"
    assert form["scope"] == SCORE_SCOPE
    assertion = jwt.decode(
        form["client_assertion"],
        keys.tool_key().public_key(),
        algorithms=["RS256"],
        audience=f"{ISSUER}/mod/lti/token.php",
    )
    assert assertion["iss"] == assertion["sub"] == CLIENT_ID
    assert jwt.get_unverified_header(form["client_assertion"])["kid"] == keys.tool_kid()

    request = scores_route.calls[0].request
    assert request.headers["authorization"] == "Bearer tok"
    assert request.headers["content-type"] == "application/vnd.ims.lis.v1.score+json"
    body = json.loads(request.content)
    assert body["scoreGiven"] == 7.5
    assert body["scoreMaximum"] == 10
    assert body["userId"] == user.lti_sub
    assert body["comment"] == "2 of 3 tasks"
    assert body["activityProgress"] == "Completed"
    assert body["gradingProgress"] == "FullyGraded"
    assert body["timestamp"]
    # a dead Moodle must not hold the publication for minutes
    for call in (*token_route.calls, *scores_route.calls):
        assert call.request.extensions["timeout"]["connect"] == TIMEOUT_S == 10


def test_publish_score_without_lineitem_raises(session: Session) -> None:
    practice, user = _practice_and_user(session)
    practice.lineitem_url = None
    with pytest.raises(ValueError):
        publish_score(practice, user, 1, 1, "", token="tok")
