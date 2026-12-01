from pathlib import Path

from app.config import Settings
from app.sandbox.base import Sandbox
from app.sandbox.jobe import JobeSandbox
from app.sandbox.judge0 import Judge0Sandbox


def get_sandbox(settings: Settings) -> Sandbox:
    if settings.sandbox == "judge0":
        return Judge0Sandbox(settings.judge0_url, auth_token=settings.judge0_auth_token)
    if settings.sandbox == "jobe":
        try:
            key = Path(settings.jobe_api_key_file).read_text().strip()
        except OSError:
            # no key yet (Jobe has not started): runs are refused, 403 -> internal
            key = ""
        # one Jobe user per run: max_parallel submissions at once share them all
        parallel = max(1, settings.jobe_users // settings.max_parallel)
        return JobeSandbox(settings.jobe_url, api_key=key, parallel=parallel)
    raise ValueError(f"unknown sandbox: {settings.sandbox}")
