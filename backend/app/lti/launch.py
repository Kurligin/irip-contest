import re
import secrets
import time
from typing import Annotated, Any
from urllib.parse import parse_qsl, urlencode

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.lti import keys
from app.models import Course, CourseStudent, CourseTeacher, Practice, User

router = APIRouter(prefix="/lti")

CLAIM = "https://purl.imsglobal.org/spec/lti/claim/"
AGS_CLAIM = "https://purl.imsglobal.org/spec/lti-ags/claim/endpoint"
INSTRUCTOR = "membership#Instructor"
STATE_TTL = 600
# seconds of clock skew allowed between Moodle and the tool for iat/exp
LEEWAY = 30
PENDING_MAX = 10_000
CLEANUP_EVERY = 60

# one cookie per login, so two tabs starting a launch at once do not clash
STATE_COOKIE = "lti_state_"

# state -> (nonce, expires_at); the state is also bound to the browser by a cookie.
# Popping it on launch makes both state and nonce single-use.
# shortcut: one uvicorn process only; move to a table if we run several workers
pending: dict[str, tuple[str, float]] = {}
_next_cleanup = 0.0


async def _params(request: Request) -> dict[str, str]:
    """Query plus urlencoded body: LTI never posts multipart, so no form parser dep."""
    params = dict(request.query_params)
    if request.method == "POST":
        try:
            params.update(parse_qsl((await request.body()).decode()))
        except UnicodeDecodeError as exc:
            raise HTTPException(400, "request body is not UTF-8") from exc
    return params


@router.api_route("/login", methods=["GET", "POST"])
async def login(request: Request) -> RedirectResponse:
    params = await _params(request)
    settings = get_settings()
    if params.get("iss") != settings.lti_issuer:
        raise HTTPException(400, "unknown issuer")
    if params.get("client_id", settings.lti_client_id) != settings.lti_client_id:
        raise HTTPException(400, "unknown client_id")
    if not params.get("login_hint") or not params.get("target_link_uri"):
        raise HTTPException(400, "login_hint and target_link_uri are required")

    global _next_cleanup
    now = time.monotonic()
    if now >= _next_cleanup or len(pending) >= PENDING_MAX:
        for expired in [s for s, (_, exp) in pending.items() if exp < now]:
            del pending[expired]
        _next_cleanup = now + CLEANUP_EVERY
    if len(pending) >= PENDING_MAX:
        raise HTTPException(429, "too many logins in progress, try again later")
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    pending[state] = (nonce, now + STATE_TTL)

    query = {
        "response_type": "id_token",
        "scope": "openid",
        "response_mode": "form_post",
        "prompt": "none",
        "client_id": settings.lti_client_id,
        # Moodle checks it against the registered redirect URIs
        "redirect_uri": params["target_link_uri"],
        "login_hint": params["login_hint"],
        "state": state,
        "nonce": nonce,
    }
    if "lti_message_hint" in params:
        query["lti_message_hint"] = params["lti_message_hint"]
    response = RedirectResponse(f"{settings.lti_auth_url}?{urlencode(query)}", 302)
    https = request.url.scheme == "https"
    # SameSite=None needs Secure; on plain http only Lax is accepted by browsers,
    # and then the cookie reaches the launch only if Moodle and the tool are same-site
    response.set_cookie(
        STATE_COOKIE + state,
        state,
        max_age=STATE_TTL,
        path="/lti",
        httponly=True,
        secure=https,
        samesite="none" if https else "lax",
    )
    return response


def _verify(id_token: str, state: str, cookie_state: str) -> dict[str, Any]:
    if not state.isascii():
        raise HTTPException(400, "malformed state")
    # login CSRF: the launch must come to the browser that started the login
    if not state or not secrets.compare_digest(state.encode(), cookie_state.encode()):
        raise HTTPException(401, "state does not match this browser")
    entry = pending.get(state)
    if entry is None or entry[1] < time.monotonic():
        raise HTTPException(401, "unknown or used state")
    settings = get_settings()
    try:
        kid = jwt.get_unverified_header(id_token).get("kid", "")
        # fetched before the state is spent, so a JWKS outage can be retried
        key = keys.platform_key(kid)
    except (jwt.PyJWTError, KeyError) as exc:
        raise HTTPException(401, f"invalid id_token: {exc}") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "platform JWKS unavailable") from exc
    if pending.pop(state, None) is None:  # a concurrent launch spent it first
        raise HTTPException(401, "unknown or used state")
    try:
        claims: dict[str, Any] = jwt.decode(
            id_token,
            key,
            algorithms=["RS256"],
            audience=settings.lti_client_id,
            issuer=settings.lti_issuer,
            leeway=LEEWAY,
            options={"require": ["exp", "iat", "sub", "nonce"]},
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(401, f"invalid id_token: {exc}") from exc
    if claims["nonce"] != entry[0]:
        raise HTTPException(401, "nonce mismatch")
    if claims.get(CLAIM + "deployment_id") != settings.lti_deployment_id:
        raise HTTPException(401, "unknown deployment")
    if not claims.get(CLAIM + "context") or not claims.get(CLAIM + "resource_link"):
        raise HTTPException(401, "not a resource link launch")
    return claims


def _upsert_user(session: Session, claims: dict[str, Any], teacher: bool) -> User:
    sub = str(claims["sub"])
    moodle_id = int(sub) if sub.isdigit() else None
    user = session.scalars(select(User).where(User.lti_sub == sub)).first()
    if user is None and moodle_id is not None:
        # a student added by group sync before the first LTI launch
        user = session.scalars(
            select(User).where(User.lti_sub.is_(None), User.moodle_user_id == moodle_id)
        ).first()
    if user is None:
        user = User()
        session.add(user)
    user.lti_sub = sub
    user.moodle_user_id = moodle_id
    # surname first, as in university lists; "name" only when parts are missing
    name = " ".join(
        filter(None, [claims.get("family_name"), claims.get("given_name")])
    ) or claims.get("name")
    user.name = name or user.name
    user.is_teacher = teacher
    return user


@router.post("/launch")
def launch(
    request: Request,
    params: Annotated[dict[str, str], Depends(_params)],
    session: Annotated[Session, Depends(get_session)],
) -> RedirectResponse:
    # sync on purpose: JWKS fetch and DB calls run in the threadpool
    state = params.get("state", "")
    claims = _verify(
        params.get("id_token", ""), state, request.cookies.get(STATE_COOKIE + state, "")
    )
    teacher = any(INSTRUCTOR in role for role in claims.get(CLAIM + "roles", []))
    context = claims[CLAIM + "context"]
    link = claims[CLAIM + "resource_link"]

    user = _upsert_user(session, claims, teacher)
    course = session.scalars(
        select(Course).where(Course.lti_context_id == str(context["id"]))
    ).first() or Course(lti_context_id=str(context["id"]))
    course.title = context.get("title") or course.title
    session.add(course)
    practice = session.scalars(
        select(Practice).where(Practice.lti_resource_link_id == str(link["id"]))
    ).first() or Practice(lti_resource_link_id=str(link["id"]), course=course)
    practice.title = link.get("title") or practice.title
    lineitem = claims.get(AGS_CLAIM, {}).get("lineitem")
    practice.lineitem_url = lineitem or practice.lineitem_url
    session.add(practice)
    session.flush()
    if teacher:
        session.merge(CourseTeacher(user_id=user.id, course_id=course.id))
    else:
        session.execute(
            delete(CourseTeacher).where(
                CourseTeacher.user_id == user.id, CourseTeacher.course_id == course.id
            )
        )
        session.merge(CourseStudent(user_id=user.id, course_id=course.id))
    session.commit()

    # a new login never inherits anything from someone else's session
    request.session.clear()
    request.session["user_id"] = user.id
    target = "/teacher/practice" if teacher else "/practice"
    response = RedirectResponse(f"{target}/{practice.id}", 302)
    response.delete_cookie(STATE_COOKIE + state, path="/lti")
    return response


def message_page(text: str, status_code: int) -> HTMLResponse:
    """A page with one line for a person: there is no frontend to show the error."""
    return HTMLResponse(
        '<!doctype html><html lang="ru"><meta charset="utf-8"><title>Практика</title>'
        f'<p style="font:16px sans-serif;margin:24px">{text}</p></html>',
        status_code,
    )


@router.get("/open/{practice_id}")
def open_in_moodle(
    practice_id: str,
    request: Request,
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    """A page of the tool opened outside Moodle: forget who was logged in here and
    let Moodle launch the practice again for whoever is logged in there. The address
    comes from the settings and the database only."""
    request.session.clear()
    moodle = get_settings().moodle_url.rstrip("/")
    if not moodle:
        return message_page("Откройте практику из курса в СДО", 503)
    # an id Postgres cannot hold is an unknown practice, not an error
    known = re.fullmatch(r"[0-9]{1,9}", practice_id)
    practice = session.get(Practice, int(practice_id)) if known else None
    if practice is None:
        return RedirectResponse(f"{moodle}/my/", 302)
    # resource_link.id of a Moodle launch is the activity's instance, `l` of view.php
    # forceview: on a phone Moodle would launch outside the frame, and the page would be
    # sent here again and again (lti_get_launch_container in mod/lti/locallib.php)
    query = urlencode({"l": practice.lti_resource_link_id, "forceview": 1})
    return RedirectResponse(f"{moodle}/mod/lti/view.php?{query}", 302)


@router.get("/jwks")
def jwks() -> dict[str, list[dict[str, Any]]]:
    return keys.tool_jwks()
