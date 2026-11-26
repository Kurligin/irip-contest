"""Course groups from Moodle web services (`core_group_*`)."""

from typing import Any

import httpx
from sqlalchemy import delete, select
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

    Students not yet seen via LTI get a `User` with `lti_sub=None`; the LTI login
    fills it in later. Groups gone from Moodle are kept (settings and batch runs
    refer to them) but lose their members. Commits the session.
    """
    async with httpx.AsyncClient(timeout=30) as client:
        remote = await call(
            client, "core_group_get_course_groups", courseid=course.lti_context_id
        )
        members = (
            await call(
                client,
                "core_group_get_group_members",
                groupids=[g["id"] for g in remote],
            )
            if remote
            else []
        )
    userids = {int(m["groupid"]): [int(u) for u in m["userids"]] for m in members}

    existing = {
        g.moodle_group_id: g
        for g in session.scalars(select(Group).where(Group.course_id == course.id))
    }
    session.execute(
        delete(Membership).where(
            Membership.group_id.in_([g.id for g in existing.values()])
        )
    )
    users: dict[int, User] = {}
    for item in remote:
        group = existing.get(int(item["id"]))
        if group is None:
            group = Group(course_id=course.id, moodle_group_id=int(item["id"]))
            session.add(group)
        group.name = item["name"]
        session.flush()
        for moodle_id in userids.get(int(item["id"]), []):
            user = (
                users.get(moodle_id)
                or session.scalars(
                    select(User).where(User.moodle_user_id == moodle_id).limit(1)
                ).first()
            )
            if user is None:
                user = User(moodle_user_id=moodle_id)
                session.add(user)
                session.flush()
            users[moodle_id] = user
            session.add(Membership(user_id=user.id, group_id=group.id))
    session.commit()
    return len(remote)
