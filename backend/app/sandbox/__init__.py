from app.config import Settings
from app.sandbox.base import Sandbox
from app.sandbox.judge0 import Judge0Sandbox


def get_sandbox(settings: Settings) -> Sandbox:
    if settings.sandbox == "judge0":
        return Judge0Sandbox(settings.judge0_url, auth_token=settings.judge0_auth_token)
    raise ValueError(f"unknown sandbox: {settings.sandbox}")
