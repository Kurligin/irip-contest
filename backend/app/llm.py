import json
import re
from typing import Any, Protocol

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
        data = json.loads(strip_fence(answer))
        if not isinstance(data, dict):
            raise ValueError(f"expected a JSON object, got: {answer[:200]}")
        return data

    async def complete_code(self, system: str, user: str, lang: str) -> str:
        return strip_fence(await self._ask(system, user))
