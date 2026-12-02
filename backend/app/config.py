from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    secret_key: str
    # Secure flag on the session cookie; turn on behind https
    cookie_secure: bool = False
    judge0_url: str = ""
    judge0_auth_token: str = ""
    # second sandbox for comparison, used with sandbox = "jobe"
    jobe_url: str = ""
    # the key Jobe's container makes, in the volume it shares with app and worker
    jobe_api_key_file: str = ""
    # users of the Jobe image (its build arg JOBE_USERS): runs Jobe does at once
    jobe_users: int = 4
    sandbox: str = "judge0"
    # statement examples run right after a submission, this many at a time for the
    # whole service (the worker's own loop); the rest wait in the queue
    examples_parallel: int = 2
    moodle_url: str = ""
    moodle_ws_token: str = ""
    lti_issuer: str = ""
    lti_client_id: str = ""
    lti_deployment_id: str = ""
    lti_auth_url: str = ""
    lti_token_url: str = ""
    lti_jwks_url: str = ""
    lti_private_key_path: str = ""
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    # gigachat: Sber API with its own OAuth; llm_base_url and llm_api_key unused
    llm_provider: Literal["openai", "gigachat"] = "openai"
    gigachat_auth_key: str = ""
    gigachat_scope: str = "GIGACHAT_API_PERS"
    gigachat_base_url: str = "https://api.giga.chat/v1"
    # Минцифры root CA; read on the first GigaChat call, not at startup
    gigachat_ca_file: str = str(
        Path(__file__).resolve().parents[1] / "certs" / "russian_trusted_root_ca.pem"
    )
    max_parallel: int = 4
    run_hour: int = 3
    tz: str = "Europe/Moscow"
    # built frontend; empty — frontend/dist next to the backend
    frontend_dist: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
