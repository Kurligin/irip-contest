from app.config import Settings
from app.sandbox.base import Sandbox
from app.sandbox.jobe import JobeSandbox
from app.sandbox.judge0 import Judge0Sandbox

# Jobe users kept for the app (reference checks, test generation): the worker gets the
# rest, so the two never run more at once than Jobe has users (JOBE_USERS)
APP_JOBE_RUNS = 1

_jobe: dict[tuple[str, str, int], JobeSandbox] = {}


def get_sandbox(settings: Settings, worker: bool = False) -> Sandbox:
    if settings.sandbox == "judge0":
        return Judge0Sandbox(settings.judge0_url, auth_token=settings.judge0_auth_token)
    if settings.sandbox == "jobe":
        app_runs = min(APP_JOBE_RUNS, settings.jobe_users - 1)
        parallel = max(1, settings.jobe_users - app_runs if worker else app_runs)
        key = (settings.jobe_url, settings.jobe_api_key_file, parallel)
        # one per process and share: the app makes a sandbox per request, and its
        # requests must share one gate of `parallel` runs
        if key not in _jobe:
            key_file = settings.jobe_api_key_file
            _jobe[key] = JobeSandbox(
                settings.jobe_url, parallel=parallel, key_file=key_file
            )
        return _jobe[key]
    raise ValueError(f"unknown sandbox: {settings.sandbox}")
