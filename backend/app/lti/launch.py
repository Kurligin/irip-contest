import secrets
import time
from typing import Annotated, Any
from urllib.parse import parse_qsl, urlencode

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_session
from app.lti import keys
from app.models import Course, Practice, User

router = APIRouter(prefix="/lti")

CLAIM = "https://purl.imsglobal.org/spec/lti/claim/"
AGS_CLAIM = "https://purl.imsglobal.org/spec/lti-ags/claim/endpoint"
INSTRUCTOR = "membership#Instructor"
STATE_TTL = 600

STATE_COOKIE = "lti_state"

# state -> (nonce, expires_at); the state is also bound to the browser by a cookie.
# Popping it on launch makes both state and nonce single-use.
# shortcut: one uvicorn process only; move to a table if we run several workers
pending: dict[str, tuple[str, float]] = {}


async def _params(request: Request) -> dict[str, str]:
    """Query plus urlencoded body: LTI never posts multipart, so no form parser dep."""
    params = dict(request.query_params)
    if request.method == "POST":
        params.update(parse_qsl((await request.body()).decode()))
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

    now = time.monotonic()
    for expired in [s for s, (_, exp) in pending.items() if exp < now]:
        del pending[expired]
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
        STATE_COOKIE,
        state,
        max_age=STATE_TTL,
        path="/lti",
        httponly=True,
        secure=https,
        samesite="none" if https else "lax",
    )
    return response


def _verify(id_token: str, state: str, cookie_state: str) -> dict[str, Any]:
    # login CSRF: the launch must come to the browser that started the login
    if not state or not secrets.compare_digest(state, cookie_state):
        raise HTTPException(401, "state does not match this browser")
    entry = pending.pop(state, None)
    if entry is None or entry[1] < time.monotonic():
        raise HTTPException(401, "unknown or used state")
    settings = get_settings()
    try:
        kid = jwt.get_unverified_header(id_token).get("kid", "")
        claims: dict[str, Any] = jwt.decode(
            id_token,
            keys.platform_key(kid),
            algorithms=["RS256"],
            audience=settings.lti_client_id,
            issuer=settings.lti_issuer,
            options={"require": ["exp", "iat", "sub", "nonce"]},
        )
    except (jwt.PyJWTError, KeyError) as exc:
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
    name = claims.get("name") or " ".join(
        filter(None, [claims.get("given_name"), claims.get("family_name")])
    )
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
    claims = _verify(
        params.get("id_token", ""),
        params.get("state", ""),
        request.cookies.get(STATE_COOKIE, ""),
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
    session.commit()

    same_user = request.session.get("user_id") == user.id
    courses = set(request.session.get("teacher_courses", [])) if same_user else set()
    if teacher:
        courses.add(course.id)
    else:
        courses.discard(course.id)
    # a new login never inherits anything from someone else's session
    request.session.clear()
    request.session["user_id"] = user.id
    request.session["teacher_courses"] = sorted(courses)
    target = "/teacher/practice" if teacher else "/practice"
    response = RedirectResponse(f"{target}/{practice.id}", 302)
    response.delete_cookie(STATE_COOKIE, path="/lti")
    return response


@router.get("/jwks")
def jwks() -> dict[str, list[dict[str, Any]]]:
    return keys.tool_jwks()
