import asyncio
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Course, Group, Membership, User
from app.moodle_ws import MoodleError, sync_groups

MOODLE = "http://moodle.test"
ENDPOINT = f"{MOODLE}/webservice/rest/server.php"


@pytest.fixture(autouse=True)
def moodle_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "moodle_url", MOODLE)
    monkeypatch.setattr(get_settings(), "moodle_ws_token", "tok")


@pytest.fixture
def course(session: Session) -> Course:
    course = Course(lti_context_id="7", title="Algo")
    session.add(course)
    session.commit()
    return course


def mock_moodle(groups: dict[int, list[int]]) -> respx.Route:
    def reply(request: httpx.Request) -> httpx.Response:
        items = httpx.QueryParams(request.content.decode()).multi_items()
        form = dict(items)
        assert form["wstoken"] == "tok"
        assert "wstoken" not in request.url.params
        if form["wsfunction"] == "core_group_get_course_groups":
            assert form["courseid"] == "7"
            body: Any = [
                {"id": gid, "courseid": 7, "name": f"G{gid}"} for gid in groups
            ]
        else:
            asked = [int(v) for k, v in items if k.startswith("groupids[")]
            assert sorted(asked) == sorted(groups)
            body = [{"groupid": g, "userids": groups[g]} for g in asked]
        return httpx.Response(200, json=body)

    return respx.post(ENDPOINT).mock(side_effect=reply)


def memberships(session: Session) -> set[tuple[int, int | None]]:
    rows = session.execute(
        select(User.moodle_user_id, Group.moodle_group_id)
        .join(Membership, Membership.user_id == User.id)
        .join(Group, Group.id == Membership.group_id)
    )
    return {(u, g) for u, g in rows}


@respx.mock
def test_sync_creates_groups_and_members(session: Session, course: Course) -> None:
    mock_moodle({10: [101, 102], 11: [103]})

    assert asyncio.run(sync_groups(session, course)) == 2

    groups = session.scalars(select(Group).order_by(Group.moodle_group_id)).all()
    assert [(g.moodle_group_id, g.name) for g in groups] == [(10, "G10"), (11, "G11")]
    assert memberships(session) == {(101, 10), (102, 10), (103, 11)}
    users = session.scalars(select(User)).all()
    assert len(users) == 3
    assert all(u.lti_sub is None and not u.is_teacher for u in users)


@respx.mock
def test_sync_is_idempotent(session: Session, course: Course) -> None:
    mock_moodle({10: [101, 102], 11: [103]})

    asyncio.run(sync_groups(session, course))
    assert asyncio.run(sync_groups(session, course)) == 2

    assert len(session.scalars(select(Group)).all()) == 2
    assert len(session.scalars(select(User)).all()) == 3
    assert len(memberships(session)) == 3


@respx.mock
def test_member_moved_between_groups(session: Session, course: Course) -> None:
    known = User(lti_sub="sub-101", moodle_user_id=101, name="Ann")
    session.add(known)
    session.commit()
    mock_moodle({10: [101, 102], 11: [103]})
    asyncio.run(sync_groups(session, course))

    respx.clear()
    mock_moodle({10: [102], 11: [101, 103]})
    asyncio.run(sync_groups(session, course))

    assert memberships(session) == {(102, 10), (101, 11), (103, 11)}
    # the user who already came via LTI is reused, not duplicated
    assert len(session.scalars(select(User)).all()) == 3
    assert (
        session.scalars(select(User).where(User.moodle_user_id == 101)).one() is known
    )


@respx.mock
def test_ws_error_raises_readable(session: Session, course: Course) -> None:
    respx.post(ENDPOINT).mock(
        return_value=httpx.Response(
            200,
            json={
                "exception": "webservice_access_exception",
                "errorcode": "accessexception",
                "message": "Access control exception",
            },
        )
    )

    with pytest.raises(MoodleError, match="accessexception.*Access control exception"):
        asyncio.run(sync_groups(session, course))
