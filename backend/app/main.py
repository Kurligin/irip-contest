from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.middleware.sessions import SessionMiddleware

from app import models  # noqa: F401  registers tables on Base.metadata
from app.config import get_settings
from app.db import Base, engine
from app.lti import keys, launch


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # prototype: no migrations, tables are created on start
    Base.metadata.create_all(engine)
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


@app.get("/api/health")
def health() -> dict[str, bool]:
    return {"ok": True}
