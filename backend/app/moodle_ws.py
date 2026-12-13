"""Moodle web services: course groups (`core_group_*`), course contents and files,
the gradebook as it is now."""

import logging
import re
from typing import Any

import httpx
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Course, Group, Membership, User

log = logging.getLogger("app.moodle_ws")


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


async def download(client: httpx.AsyncClient, fileurl: str, max_bytes: int) -> bytes:
    """A file of `core_course_get_contents` through `webservice/pluginfile.php`.

    Only the path of `fileurl` is used, on MOODLE_URL: the address Moodle puts
    in it may not be reachable from here, and a foreign host is never fetched.
    """
    settings = get_settings()
    _, sep, rest = fileurl.partition("/pluginfile.php/")
    if not sep or not settings.moodle_url or not settings.moodle_ws_token:
        raise MoodleError("файл недоступен: нет адреса или токена СДО")
    url = settings.moodle_url.rstrip("/") + "/webservice/pluginfile.php/" + rest
    # pluginfile.php takes the token only in the query string
    params = {"token": settings.moodle_ws_token}
    try:
        async with client.stream("GET", url.split("?")[0], params=params) as resp:
            if resp.status_code != 200:
                log.warning("moodle file: HTTP %s", resp.status_code)
                raise MoodleError("СДО не отдало файл")
            data = bytearray()
            async for chunk in resp.aiter_bytes():
                data += chunk
                if len(data) > max_bytes:
                    raise MoodleError(f"файл больше {max_bytes // 2**20} МБ")
    except httpx.HTTPError as exc:
        log.warning("moodle file: %s", type(exc).__name__)
        raise MoodleError("СДО не отдало файл") from exc
    if resp.headers.get("content-type", "").startswith("application/json"):
        # a token without downloadfiles or the right to the file: {"error": ...}
        raise MoodleError("СДО не отдало файл: нет прав на скачивание")
    return bytes(data)


async def journal_grades(
    course: Course, group: Group, lineitem_url: str
) -> dict[int, dict[str, Any]]:
    """The group's entries of one gradebook item, by Moodle user id.

    Only this service tells a grade typed by hand in Moodle (`gradeisoverridden`):
    AGS results hold just the number. A user without an answer is left out.
    """
    item = re.search(r"/lineitems/(\d+)/lineitem", lineitem_url)
    if item is None:
        raise MoodleError("the line item is not a Moodle gradebook item")
    async with httpx.AsyncClient(timeout=30) as client:
        report = await call(
            client,
            "gradereport_user_get_grade_items",
            courseid=course.lti_context_id,
            groupid=group.moodle_group_id,
        )
    return {
        int(person["userid"]): entry
        for person in report["usergrades"]
        for entry in person["gradeitems"]
        if entry["id"] == int(item[1]) and entry.get("gradeisoverridden") is not None
    }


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
