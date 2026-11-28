from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import current_user
from app.config import get_settings
from app.models import LANGS, User
from app.sandbox import get_sandbox
from app.sandbox.base import Sandbox
from app.sandbox.versions import language_versions

router = APIRouter(prefix="/api")


def sandbox_dep() -> Sandbox:
    return get_sandbox(get_settings())


@router.get("/languages")
async def languages(
    _: Annotated[User, Depends(current_user)],
    sandbox: Annotated[Sandbox, Depends(sandbox_dep)],
) -> dict[str, str]:
    """What the work is checked with: language -> label with the version, as the
    sandbox reports it ("Python (3.8.1)"). Empty when the sandbox does not answer."""
    versions = await language_versions(sandbox)
    return {lang: versions[lang] for lang in LANGS if lang in versions}
