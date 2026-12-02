from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import current_user
from app.config import get_settings
from app.models import User
from app.sandbox import get_sandbox
from app.sandbox.base import Sandbox
from app.sandbox.langs import VARIANTS
from app.sandbox.versions import language_versions

router = APIRouter(prefix="/api")


def sandbox_dep() -> Sandbox:
    return get_sandbox(get_settings())


@router.get("/languages")
async def languages(
    _: Annotated[User, Depends(current_user)],
    sandbox: Annotated[Sandbox, Depends(sandbox_dep)],
) -> dict[str, str]:
    """What the work is checked with: language variant -> its name with the version,
    as the sandbox reports it ("C++ 20 (GCC 9.2.0)"), only the variants it has. When
    the sandbox does not answer, the variants it runs with the versions of our table."""
    versions = await language_versions(sandbox)
    runs = sandbox.languages()
    return versions or {key: v.name for key, v in VARIANTS.items() if key in runs}
