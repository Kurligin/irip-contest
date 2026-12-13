import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException
from starlette.middleware.sessions import SessionMiddleware

from app import models  # registers tables on Base.metadata
from app.api import languages, materials, me, student, teacher
from app.config import get_settings
from app.db import engine
from app.lti import keys, launch

# httpx logs every request URL at INFO, and a Moodle file URL carries the token
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("app.main")

SESSION_SECONDS = 12 * 3600  # a study day; Moodle starts a new one on every launch


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # prototype: no migrations, the schema is brought up to the models on start
    with engine.begin() as conn:
        models.sync_schema(conn)
        models.fail_interrupted_generations(conn)
    if get_settings().lti_private_key_path:
        keys.tool_key()  # create the tool key on first start, not on first launch
    yield


app = FastAPI(title="irip-contest", lifespan=lifespan)
# Lax: the session is set by the launch response and read by same-site navigation
app.add_middleware(
    SessionMiddleware,
    secret_key=get_settings().secret_key,
    max_age=SESSION_SECONDS,
    same_site="lax",
    https_only=get_settings().cookie_secure,
)
app.include_router(launch.router)
app.include_router(me.router)
app.include_router(languages.router)
app.include_router(student.router)
app.include_router(teacher.router)
app.include_router(materials.router)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException) -> Response:
    """A failed launch is a page in the Moodle frame: a line of text, not JSON."""
    html = "text/html" in request.headers.get("accept", "")
    if not (html and request.url.path.startswith("/lti/")):
        return await http_exception_handler(request, exc)
    log.warning("launch failed: %s %s", exc.status_code, exc.detail)
    text = "СДО не отвечает" if exc.status_code == 502 else "Практика не открылась"
    return launch.message_page(f"{text}, обновите страницу", exc.status_code)


@app.get("/api/health")
def health() -> dict[str, bool]:
    return {"ok": True}


def mount_frontend(target: FastAPI, dist: Path) -> None:
    """Serve the built frontend: assets and index.html for client-side routes."""
    index = dist / "index.html"

    def spa(path: str) -> FileResponse:
        return FileResponse(index)

    # only the app's own pages: /api/* and /lti/* keep their 404s
    for prefix in ("/practice", "/teacher"):
        target.add_api_route(prefix + "/{path:path}", spa, include_in_schema=False)
    target.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")


# repo root/frontend/dist; in the image /app/frontend/dist
_dist = Path(
    get_settings().frontend_dist
    or Path(__file__).resolve().parents[2] / "frontend" / "dist"
)
if (_dist / "index.html").is_file():
    mount_frontend(app, _dist)
