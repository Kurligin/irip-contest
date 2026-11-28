from app.config import Settings
from app.sandbox.base import Sandbox
from app.sandbox.jobe import JobeSandbox
from app.sandbox.judge0 import Judge0Sandbox


def get_sandbox(settings: Settings) -> Sandbox:
    if settings.sandbox == "judge0":
        return Judge0Sandbox(settings.judge0_url, auth_token=settings.judge0_auth_token)
    if settings.sandbox == "jobe":
        return JobeSandbox(settings.jobe_url)
    raise ValueError(f"unknown sandbox: {settings.sandbox}")
