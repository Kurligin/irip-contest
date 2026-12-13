import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import event, select
from sqlalchemy.orm import ORMExecuteState, Session

from app.config import get_settings
from app.db import Base, _make_engine
from app.models import Course, Group, Membership, User
from app.moodle_ws import MoodleError, journal_grades, sync_groups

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


def mock_moodle(
    groups: dict[int, list[int]],
    names: dict[int, str] | None = None,
    parts: dict[int, tuple[str, str]] | None = None,
) -> respx.Route:
    def reply(request: httpx.Request) -> httpx.Response:
        form = dict(httpx.QueryParams(request.content.decode()).multi_items())
        assert form["wstoken"] == "tok"
        assert "wstoken" not in request.url.params
        assert form["courseid"] == "7"
        if form["wsfunction"] == "core_group_get_course_groups":
            body: Any = [
                {"id": gid, "courseid": 7, "name": f"G{gid}"} for gid in groups
            ]
        else:
            assert form["wsfunction"] == "core_enrol_get_enrolled_users"
            uids = {u for members in groups.values() for u in members}
            body = [
                {
                    "id": uid,
                    "fullname": (names or {}).get(uid, f"User {uid}"),
                    **(
                        {"lastname": parts[uid][0], "firstname": parts[uid][1]}
                        if parts and uid in parts
                        else {}
                    ),
                    "groups": [
                        {"id": g, "name": f"G{g}", "description": ""}
                        for g, members in groups.items()
                        if uid in members
                    ],
                }
                for uid in sorted(uids)
            ]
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


@respx.mock
def test_sync_fills_names_once(session: Session, course: Course) -> None:
    known = User(lti_sub="sub-101", moodle_user_id=101, name="Ann (LTI)")
    session.add(known)
    session.commit()
    mock_moodle({10: [101, 102]}, names={101: "Ann Moodle", 102: "Bob Smith"})

    asyncio.run(sync_groups(session, course))

    names = dict(session.execute(select(User.moodle_user_id, User.name)).all())
    # a name already set (by LTI) is kept, an empty one is filled from Moodle
    assert names == {101: "Ann (LTI)", 102: "Bob Smith"}


@respx.mock
def test_concurrent_sync_retries_on_conflict(tmp_path: Path, course: Course) -> None:
    """Another process commits the same group between our read and our write."""
    engine = _make_engine(f"sqlite:///{tmp_path / 'race.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as setup:
        setup.add(Course(id=course.id, lti_context_id="7", title="Algo"))
        setup.commit()
    mock_moodle({10: [101]})
    raced = False

    def rival_commits(state: ORMExecuteState) -> None:
        nonlocal raced
        if state.is_delete and not raced:
            raced = True
            with Session(engine) as rival:
                rival.add(Group(course_id=course.id, moodle_group_id=10, name="G10"))
                rival.commit()

    with Session(engine) as mine:
        event.listen(mine, "do_orm_execute", rival_commits)
        mine_course = mine.get(Course, course.id)
        assert mine_course is not None
        assert asyncio.run(sync_groups(mine, mine_course)) == 1
        assert raced
        assert memberships(mine) == {(101, 10)}
        assert len(mine.scalars(select(Group)).all()) == 1
    engine.dispose()


@respx.mock
def test_sync_names_surname_first(session: Session, course: Course) -> None:
    mock_moodle(
        {10: [103]}, names={103: "Мария Новикова"}, parts={103: ("Новикова", "Мария")}
    )

    asyncio.run(sync_groups(session, course))

    assert session.scalar(select(User.name)) == "Новикова Мария"


LINEITEM = f"{MOODLE}/mod/lti/services.php/7/lineitems/9/lineitem?type_id=1"


@respx.mock
def test_journal_grades_of_one_item(session: Session, course: Course) -> None:
    def person(uid: int, overridden: bool | None) -> dict[str, Any]:
        other = {"id": 3, "graderaw": 1.0, "gradeisoverridden": True}
        ours = {"id": 9, "graderaw": 7.0, "gradeisoverridden": overridden}
        return {"userid": uid, "gradeitems": [other, ours]}

    reply = {"usergrades": [person(70, True), person(71, False), person(72, None)]}
    route = respx.post(ENDPOINT).respond(json=reply)
    group = Group(course=course, moodle_group_id=4, name="G")
    session.add(group)
    session.commit()
    got = asyncio.run(journal_grades(course, group, LINEITEM))
    # 72: Moodle did not say whether it is overridden, so it is not an answer
    assert {u: i["gradeisoverridden"] for u, i in got.items()} == {70: True, 71: False}
    form = dict(httpx.QueryParams(route.calls.last.request.content.decode()))
    assert form["wsfunction"] == "gradereport_user_get_grade_items"
    assert (form["courseid"], form["groupid"]) == ("7", "4")


def test_journal_grades_needs_a_moodle_lineitem(course: Course) -> None:
    group = Group(course=course, moodle_group_id=4, name="G")
    with pytest.raises(MoodleError):
        asyncio.run(journal_grades(course, group, "https://lms.test/item"))
