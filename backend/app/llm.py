import asyncio
import json
import re
import ssl
import time
import uuid
from typing import Any, Protocol

import certifi
import httpx
import openai
from openai import AsyncOpenAI

_FENCE = re.compile(r"```[\w+#-]*\n(.*?)```", re.DOTALL)


class LLMUnavailable(Exception):
    """The model endpoint failed (network, rate limit, server error)."""


class LLMClient(Protocol):
    async def complete_json(
        self, system: str, user: str, schema: dict[str, Any]
    ) -> dict[str, Any]: ...

    async def complete_code(self, system: str, user: str, lang: str) -> str: ...


def strip_fence(text: str) -> str:
    """Code from the first markdown fence, or the whole answer without one."""
    match = _FENCE.search(text)
    return match.group(1) if match else text.strip() + "\n"


def parse_json_object(answer: str) -> dict[str, Any]:
    """The JSON object in a model answer: fenced or wrapped in prose."""
    text = strip_fence(answer)
    data = json.loads(text[text.find("{") : text.rfind("}") + 1])
    if not isinstance(data, dict):
        raise ValueError(f"expected a JSON object, got: {answer[:200]}")
    return data


def _with_required(data: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    """The object itself, not the schema echoed back: GigaChat sometimes repeats it."""
    missing = [k for k in schema.get("required", []) if k not in data]
    if missing:
        raise ValueError(f"нет полей {', '.join(missing)}")
    return data


class OpenAIClient:
    """Any OpenAI-compatible endpoint (OpenRouter, vLLM, ...)."""

    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        self._client = AsyncOpenAI(
            base_url=base_url, api_key=api_key, timeout=60, max_retries=1
        )
        self._model = model

    async def _ask(self, system: str, user: str, **extra: Any) -> str:
        try:
            resp = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                **extra,
            )
        except openai.APIError as e:
            raise LLMUnavailable(str(e)) from e
        if not resp.choices:  # OpenRouter answers so when its provider failed
            raise LLMUnavailable("an answer without choices")
        return resp.choices[0].message.content or ""

    async def complete_json(
        self, system: str, user: str, schema: dict[str, Any]
    ) -> dict[str, Any]:
        # schema goes in the prompt: not every provider supports json_schema
        system += "\nОтветь только JSON по схеме:\n" + json.dumps(
            schema, ensure_ascii=False
        )
        answer = await self._ask(system, user, response_format={"type": "json_object"})
        # some providers ignore response_format and wrap JSON in a fence
        return parse_json_object(answer)

    async def complete_code(self, system: str, user: str, lang: str) -> str:
        return strip_fence(await self._ask(system, user))


# seconds before each repeat of a request GigaChat answered 429 to
RETRY_PAUSES = (2.0, 4.0)


def _retry_after(resp: httpx.Response, default: float) -> float:
    """Retry-After in seconds when the answer has it (capped at 30), else `default`."""
    try:
        return min(float(resp.headers["Retry-After"]), 30.0)
    except (KeyError, ValueError):
        return default


GIGACHAT_OAUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"


class GigaChatClient:
    """GigaChat API (Sber): OAuth token by the auth key, TLS on the Минцифры root.

    Keep one instance per process: it caches the 30-minute access token.
    """

    def __init__(
        self, auth_key: str, scope: str, model: str, base_url: str, ca_file: str
    ) -> None:
        self._auth_key = auth_key
        self._scope = scope
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._ca_file = ca_file
        self._ssl: ssl.SSLContext | None = None
        self._token = ""
        self._expires_at = 0.0  # unix seconds
        # shortcut: Freemium serves 1 request at a time (429 otherwise),
        # raise for paid plans
        self._one_at_a_time = asyncio.Semaphore(1)

    def _http(self) -> httpx.AsyncClient:
        if self._ssl is None:
            # certifi plus the Минцифры root, for this client only
            try:
                ctx = ssl.create_default_context(cafile=certifi.where())
                ctx.load_verify_locations(self._ca_file)
            except OSError as e:
                raise LLMUnavailable(
                    f"не прочитан корневой сертификат Минцифры {self._ca_file}: {e}"
                ) from e
            self._ssl = ctx
        return httpx.AsyncClient(
            verify=self._ssl, timeout=120, headers={"User-Agent": "irip-contest"}
        )

    async def _refresh_token(self, http: httpx.AsyncClient) -> None:
        resp = await http.post(
            GIGACHAT_OAUTH_URL,
            headers={
                "Authorization": f"Basic {self._auth_key}",
                "RqUID": str(uuid.uuid4()),
                "Accept": "application/json",
            },
            data={"scope": self._scope},
        )
        resp.raise_for_status()
        body = resp.json()
        self._token = body["access_token"]
        self._expires_at = body["expires_at"] / 1000  # milliseconds in the answer

    async def _chat(
        self, http: httpx.AsyncClient, body: dict[str, Any]
    ) -> httpx.Response:
        if time.time() > self._expires_at - 60:
            await self._refresh_token(http)
        return await http.post(
            f"{self._base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self._token}"},
            json=body,
        )

    async def _ask(self, system: str, user: str) -> str:
        body = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        async with self._one_at_a_time, self._http() as http:
            try:
                resp = await self._chat(http, body)
                if resp.status_code == 401:  # revoked or expired early: new token
                    self._expires_at = 0
                    resp = await self._chat(http, body)
                for pause in RETRY_PAUSES:  # too many requests: wait and repeat
                    if resp.status_code != 429:
                        break
                    await asyncio.sleep(_retry_after(resp, pause))
                    resp = await self._chat(http, body)
                resp.raise_for_status()
                return resp.json()["choices"][0]["message"]["content"] or ""
            except (httpx.HTTPError, LookupError, TypeError, ValueError) as e:
                raise LLMUnavailable(f"GigaChat: {e}") from e

    async def complete_json(
        self, system: str, user: str, schema: dict[str, Any]
    ) -> dict[str, Any]:
        # schema goes in the prompt: GigaChat's response_format is not OpenAI's
        # and json_schema is confirmed only for some models
        system += (
            "\nОтветь только JSON-объектом с данными, который соответствует этой "
            "JSON Schema (саму схему не повторяй):\n"
            + json.dumps(schema, ensure_ascii=False)
        )
        answer = await self._ask(system, user)
        try:
            return _with_required(parse_json_object(answer), schema)
        except ValueError as e:  # JSONDecodeError included
            retry = (
                f"{user}\n\nПрошлый ответ не подошёл ({e}). "
                "Ответь только JSON-объектом с данными."
            )
            return _with_required(
                parse_json_object(await self._ask(system, retry)), schema
            )

    async def complete_code(self, system: str, user: str, lang: str) -> str:
        return strip_fence(await self._ask(system, user))
