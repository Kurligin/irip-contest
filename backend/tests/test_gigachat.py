import json
import time
from collections.abc import Iterator

import certifi
import httpx
import pytest
import respx
from fastapi import HTTPException

from app.api import teacher
from app.config import get_settings
from app.llm import GIGACHAT_OAUTH_URL, GigaChatClient, LLMUnavailable, OpenAIClient

BASE = "https://giga.test/v1"
CHAT = f"{BASE}/chat/completions"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def make_client(ca_file: str = certifi.where()) -> GigaChatClient:
    # certifi's bundle stands in for the Минцифры root: any readable PEM will do
    return GigaChatClient(
        "auth-key", "GIGACHAT_API_PERS", "GigaChat-2-Max", BASE, ca_file
    )


def token(name: str, ttl_s: float = 1800) -> httpx.Response:
    expires_ms = int((time.time() + ttl_s) * 1000)
    return httpx.Response(200, json={"access_token": name, "expires_at": expires_ms})


def answer(content: str) -> httpx.Response:
    return httpx.Response(
        200, json={"choices": [{"message": {"role": "assistant", "content": content}}]}
    )


@pytest.mark.anyio
@respx.mock
async def test_token_fetched_once_and_reused() -> None:
    oauth = respx.post(GIGACHAT_OAUTH_URL).mock(return_value=token("t1"))
    chat = respx.post(CHAT).mock(return_value=answer("```python\nprint(1)\n```"))
    client = make_client()

    assert await client.complete_code("s", "u", "python") == "print(1)\n"
    assert await client.complete_code("s", "u", "python") == "print(1)\n"

    assert oauth.call_count == 1
    req = oauth.calls[0].request
    assert req.headers["Authorization"] == "Basic auth-key"
    assert req.headers["RqUID"]
    assert req.content == b"scope=GIGACHAT_API_PERS"
    sent = chat.calls[0].request
    assert sent.headers["Authorization"] == "Bearer t1"
    assert sent.headers["User-Agent"]
    assert json.loads(sent.content)["model"] == "GigaChat-2-Max"


@pytest.mark.anyio
@respx.mock
async def test_token_refreshed_before_expiry() -> None:
    oauth = respx.post(GIGACHAT_OAUTH_URL).mock(
        side_effect=[token("t1", ttl_s=30), token("t2")]
    )
    chat = respx.post(CHAT).mock(return_value=answer("x"))
    client = make_client()

    await client.complete_code("s", "u", "python")
    await client.complete_code("s", "u", "python")  # t1 expires within 60 s

    assert oauth.call_count == 2
    assert chat.calls[1].request.headers["Authorization"] == "Bearer t2"


@pytest.mark.anyio
@respx.mock
async def test_401_gets_new_token_and_retries_once() -> None:
    oauth = respx.post(GIGACHAT_OAUTH_URL).mock(side_effect=[token("t1"), token("t2")])
    chat = respx.post(CHAT).mock(side_effect=[httpx.Response(401), answer("ok")])

    assert await make_client().complete_code("s", "u", "python") == "ok\n"
    assert oauth.call_count == 2
    assert chat.calls[1].request.headers["Authorization"] == "Bearer t2"


@pytest.mark.anyio
@respx.mock
async def test_second_401_is_llm_unavailable() -> None:
    respx.post(GIGACHAT_OAUTH_URL).mock(return_value=token("t"))
    chat = respx.post(CHAT).mock(return_value=httpx.Response(401))

    with pytest.raises(LLMUnavailable):
        await make_client().complete_code("s", "u", "python")
    assert chat.call_count == 2


@pytest.mark.anyio
@respx.mock
async def test_oauth_failure_is_llm_unavailable() -> None:
    respx.post(GIGACHAT_OAUTH_URL).mock(return_value=httpx.Response(401))
    with pytest.raises(LLMUnavailable):
        await make_client().complete_code("s", "u", "python")


@pytest.mark.anyio
async def test_missing_ca_file_fails_on_first_call(tmp_path) -> None:
    client = make_client(str(tmp_path / "nope.pem"))  # creating it does not fail
    with pytest.raises(LLMUnavailable, match="Минцифры"):
        await client.complete_code("s", "u", "python")


@pytest.mark.anyio
@respx.mock
async def test_json_from_prose_without_retry() -> None:
    respx.post(GIGACHAT_OAUTH_URL).mock(return_value=token("t"))
    chat = respx.post(CHAT).mock(return_value=answer('Вот ответ: {"tests": []} готово'))

    assert await make_client().complete_json("s", "u", {}) == {"tests": []}
    assert chat.call_count == 1


@pytest.mark.anyio
@respx.mock
async def test_bad_json_retried_once_with_error() -> None:
    respx.post(GIGACHAT_OAUTH_URL).mock(return_value=token("t"))
    chat = respx.post(CHAT).mock(
        side_effect=[answer("не люблю менять тему"), answer('{"tests": [1]}')]
    )

    assert await make_client().complete_json("s", "u", {}) == {"tests": [1]}
    retry = json.loads(chat.calls[1].request.content)["messages"][1]["content"]
    assert "не подошёл" in retry


@pytest.mark.anyio
@respx.mock
async def test_echoed_schema_is_retried() -> None:
    schema = {"type": "object", "required": ["tests"]}
    respx.post(GIGACHAT_OAUTH_URL).mock(return_value=token("t"))
    chat = respx.post(CHAT).mock(
        side_effect=[answer(json.dumps(schema)), answer('{"tests": [1]}')]
    )

    assert await make_client().complete_json("s", "u", schema) == {"tests": [1]}
    retry = json.loads(chat.calls[1].request.content)["messages"][1]["content"]
    assert "нет полей tests" in retry


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Iterator[pytest.MonkeyPatch]:
    def reset() -> None:
        get_settings.cache_clear()
        teacher.gigachat_client.cache_clear()

    reset()
    yield monkeypatch
    monkeypatch.undo()
    reset()


def test_provider_openai_by_default(env: pytest.MonkeyPatch) -> None:
    env.setenv("LLM_BASE_URL", "http://llm.test/v1")
    env.setenv("LLM_API_KEY", "k")
    env.setenv("LLM_MODEL", "m")
    assert isinstance(teacher.llm_dep(), OpenAIClient)


def test_provider_gigachat(env: pytest.MonkeyPatch) -> None:
    env.setenv("LLM_PROVIDER", "gigachat")
    env.setenv("LLM_MODEL", "GigaChat-2-Max")
    env.setenv("GIGACHAT_AUTH_KEY", "k")
    env.setenv("GIGACHAT_CA_FILE", "/nonexistent.pem")  # not read until a request
    client = teacher.llm_dep()
    assert isinstance(client, GigaChatClient)
    assert teacher.llm_dep() is client  # token cache survives between requests


def test_gigachat_without_key_is_not_configured(env: pytest.MonkeyPatch) -> None:
    env.setenv("LLM_PROVIDER", "gigachat")
    env.setenv("LLM_MODEL", "GigaChat-2-Max")
    with pytest.raises(HTTPException) as e:
        teacher.llm_dep()
    assert e.value.status_code == 503


def test_default_ca_file_is_in_repo(env: pytest.MonkeyPatch) -> None:
    with open(get_settings().gigachat_ca_file) as f:
        assert "BEGIN CERTIFICATE" in f.read()


@pytest.mark.anyio
@respx.mock
async def test_429_waits_and_repeats(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import llm

    pauses: list[float] = []

    async def no_sleep(seconds: float) -> None:
        pauses.append(seconds)

    monkeypatch.setattr(llm.asyncio, "sleep", no_sleep)
    respx.post(GIGACHAT_OAUTH_URL).mock(return_value=token("t"))
    busy = httpx.Response(429, headers={"Retry-After": "1"})
    chat = respx.post(CHAT).mock(side_effect=[busy, httpx.Response(429), answer("ok")])

    assert await make_client().complete_code("s", "u", "python") == "ok\n"
    assert chat.call_count == 3 and pauses == [1.0, 4.0]

    chat.side_effect = None
    chat.return_value = httpx.Response(429)
    with pytest.raises(LLMUnavailable):
        await make_client().complete_code("s", "u", "python")
