"""Language versions of the sandbox, cached: they change only with its image."""

import time
from collections.abc import Callable

from app.sandbox.base import Sandbox

TTL_S = 3600.0

# sandbox name -> (expires at, versions)
_cache: dict[str, tuple[float, dict[str, str]]] = {}


async def language_versions(
    sandbox: Sandbox, ttl_s: float = TTL_S, now: Callable[[], float] = time.monotonic
) -> dict[str, str]:
    """Versions from the sandbox, kept for ttl_s. An empty answer (the sandbox was
    down) is not kept, so the next call asks again."""
    cached = _cache.get(sandbox.name)
    if cached and cached[0] > now():
        return cached[1]
    versions = await sandbox.versions()
    if versions:
        _cache[sandbox.name] = (now() + ttl_s, versions)
    return versions


def clear_cache() -> None:
    _cache.clear()
