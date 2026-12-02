import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from app import models  # registers tables on Base.metadata
from app.api import languages, materials, me, student, teacher
from app.config import get_settings
from app.db import Base, engine
from app.lti import keys, launch

# httpx logs every request URL at INFO, and a Moodle file URL carries the token
logging.getLogger("httpx").setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # prototype: no migrations, tables are created on start
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        models.sync_lang_check(conn)
        models.sync_new_columns(conn)
        models.sync_draft_columns(conn)
        models.sync_generation_jobs(conn)
    if get_settings().lti_private_key_path:
        keys.tool_key()  # create the tool key on first start, not on first launch
    yield


app = FastAPI(title="irip-contest", lifespan=lifespan)
# Lax: the session is set by the launch response and read by same-site navigation
app.add_middleware(
    SessionMiddleware,
    secret_key=get_settings().secret_key,
    same_site="lax",
    https_only=get_settings().cookie_secure,
)
app.include_router(launch.router)
app.include_router(me.router)
app.include_router(languages.router)
app.include_router(student.router)
app.include_router(teacher.router)
app.include_router(materials.router)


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
