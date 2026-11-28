from functools import lru_cache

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
    sandbox: str = "judge0"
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
    max_parallel: int = 4
    run_hour: int = 3
    tz: str = "Europe/Moscow"
    # built frontend; empty — frontend/dist next to the backend
    frontend_dist: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
