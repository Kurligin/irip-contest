"""Course groups from Moodle web services (`core_group_*`)."""

from typing import Any

import httpx
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Course, Group, Membership, User


class MoodleError(RuntimeError):
    pass


def _flatten(params: dict[str, Any]) -> dict[str, str]:
    """Moodle REST wants arrays as `name[0]=a&name[1]=b`."""
    out: dict[str, str] = {}
    for key, value in params.items():
        if isinstance(value, list):
            out |= {f"{key}[{i}]": str(v) for i, v in enumerate(value)}
        else:
            out[key] = str(value)
    return out


async def call(client: httpx.AsyncClient, function: str, **params: Any) -> Any:
    settings = get_settings()
    if not settings.moodle_url or not settings.moodle_ws_token:
        raise MoodleError(
            "Moodle is not configured: set MOODLE_URL and MOODLE_WS_TOKEN"
        )
    endpoint = settings.moodle_url.rstrip("/") + "/webservice/rest/server.php"
    # the token goes in the POST body so it never lands in access logs
    data = {
        "wstoken": settings.moodle_ws_token,
        "wsfunction": function,
        "moodlewsrestformat": "json",
        **_flatten(params),
    }
    try:
        resp = await client.post(endpoint, data=data)
        resp.raise_for_status()
        result = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise MoodleError(f"{function}: Moodle request failed: {exc}") from exc
    if isinstance(result, dict) and "exception" in result:
        raise MoodleError(
            f"{function}: {result.get('errorcode')}: {result.get('message')}"
        )
    return result


async def sync_groups(session: Session, course: Course) -> int:
    """Mirror the course's Moodle groups and their members; returns the group count.

    Students not yet seen via LTI get a `User` with `lti_sub=None` and their Moodle
    full name; the LTI login fills in the rest. Groups gone from Moodle are kept
    (settings and batch runs refer to them) but lose their members. Commits the
    session; a concurrent sync of the same course (another process) is retried once.
    """
    async with httpx.AsyncClient(timeout=30) as client:
        remote = await call(
            client, "core_group_get_course_groups", courseid=course.lti_context_id
        )
        enrolled = await call(
            client, "core_enrol_get_enrolled_users", courseid=course.lti_context_id
        )
    try:
        _apply(session, course, remote, enrolled)
    except IntegrityError:
        session.rollback()
        _apply(session, course, remote, enrolled)
    return len(remote)


def _apply(
    session: Session,
    course: Course,
    remote: list[dict[str, Any]],
    enrolled: list[dict[str, Any]],
) -> None:
    existing = {
        g.moodle_group_id: g
        for g in session.scalars(select(Group).where(Group.course_id == course.id))
    }
    session.execute(
        delete(Membership).where(
            Membership.group_id.in_([g.id for g in existing.values()])
        )
    )
    groups: dict[int, Group] = {}
    for item in remote:
        group = existing.get(int(item["id"]))
        if group is None:
            group = Group(course_id=course.id, moodle_group_id=int(item["id"]))
            session.add(group)
        group.name = item["name"]
        groups[int(item["id"])] = group
    session.flush()
    for person in enrolled:
        member_of = [
            groups[g]
            for g in {int(g["id"]) for g in person.get("groups", [])}
            if g in groups
        ]
        if not member_of:
            continue
        moodle_id = int(person["id"])
        user = session.scalars(
            select(User).where(User.moodle_user_id == moodle_id).limit(1)
        ).first()
        if user is None:
            user = User(moodle_user_id=moodle_id)
            session.add(user)
        if not user.name:
            surname_first = (
                f"{person.get('lastname', '')} {person.get('firstname', '')}"
            )
            user.name = surname_first.strip() or person.get("fullname") or ""
        session.flush()
        session.add_all(Membership(user_id=user.id, group_id=g.id) for g in member_of)
    session.commit()
