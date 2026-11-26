import asyncio
import base64
import time
from typing import Any

import httpx

from app.sandbox.base import Limits, RunResult, RunStatus
from app.sandbox.langs import JUDGE0_IDS

BATCH_SIZE = 20  # Judge0 max_submission_batch_size
FIELDS = "status,stdout,stderr,compile_output,time,memory"
PENDING = {1, 2}  # In Queue, Processing


def _b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def _decode(value: str | None) -> bytes:
    return base64.b64decode(value) if value else b""


def _text(raw: bytes) -> str:
    return raw.decode(errors="replace")


def _status(status_id: int) -> RunStatus:
    if status_id == 3:
        return "ok"
    if status_id == 5:
        return "tle"
    if status_id == 6:
        return "ce"
    if 7 <= status_id <= 12:
        return "re"
    return "internal"


def _internal(message: str, wall_ms: int) -> RunResult:
    return RunResult("internal", "", message, "", None, None, wall_ms)


def _result(sub: dict[str, Any], limits: Limits, wall_ms: int) -> RunResult:
    status = _status(sub["status"]["id"])
    memory_kb = sub.get("memory")
    if status in ("ok", "re") and memory_kb and memory_kb >= limits.memory_mb * 1024:
        status = "mle"
    stdout = _decode(sub.get("stdout"))
    if len(stdout) > limits.output_kb * 1024:
        stdout = stdout[: limits.output_kb * 1024]
        status = "ole"
    seconds = sub.get("time")
    return RunResult(
        status=status,
        stdout=_text(stdout),
        stderr=_text(_decode(sub.get("stderr"))),
        compile_output=_text(_decode(sub.get("compile_output"))),
        time_ms=round(float(seconds) * 1000) if seconds is not None else None,
        memory_kb=memory_kb,
        wall_ms=wall_ms,
    )


class Judge0Sandbox:
    name = "judge0"

    def __init__(
        self,
        base_url: str,
        auth_token: str = "",
        poll_timeout_s: float = 60.0,
        poll_interval_s: float = 0.5,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = {"X-Auth-Token": auth_token} if auth_token else {}
        self.poll_timeout_s = poll_timeout_s
        self.poll_interval_s = poll_interval_s

    def languages(self) -> list[str]:
        return list(JUDGE0_IDS)

    async def run_many(
        self, lang: str, source: str, stdins: list[str], limits: Limits
    ) -> list[RunResult]:
        results: list[RunResult] = []
        async with httpx.AsyncClient(
            base_url=self.base_url, headers=self.headers, timeout=30
        ) as client:
            for i in range(0, len(stdins), BATCH_SIZE):
                chunk = stdins[i : i + BATCH_SIZE]
                started = time.monotonic()
                try:
                    batch = await self._run_batch(client, lang, source, chunk, limits)
                    results += batch
                except (httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
                    wall_ms = round((time.monotonic() - started) * 1000)
                    message = f"judge0: {exc!r}"
                    results += [_internal(message, wall_ms) for _ in chunk]
        return results

    async def _run_batch(
        self,
        client: httpx.AsyncClient,
        lang: str,
        source: str,
        stdins: list[str],
        limits: Limits,
    ) -> list[RunResult]:
        started = time.monotonic()
        submissions = [
            {
                "language_id": JUDGE0_IDS[lang],
                "source_code": _b64(source),
                "stdin": _b64(stdin),
                "cpu_time_limit": limits.time_ms / 1000,
                "memory_limit": limits.memory_mb * 1024,
                # one KB over our limit, so an overflow shows up and becomes ole
                "max_file_size": limits.output_kb + 1,
            }
            for stdin in stdins
        ]
        response = await client.post(
            "/submissions/batch",
            params={"base64_encoded": "true"},
            json={"submissions": submissions},
        )
        response.raise_for_status()
        tokens = ",".join(item["token"] for item in response.json())
        deadline = started + self.poll_timeout_s
        while True:
            response = await client.get(
                "/submissions/batch",
                params={"tokens": tokens, "base64_encoded": "true", "fields": FIELDS},
            )
            response.raise_for_status()
            subs = response.json()["submissions"]
            wall_ms = round((time.monotonic() - started) * 1000)
            if all(sub["status"]["id"] not in PENDING for sub in subs):
                return [_result(sub, limits, wall_ms) for sub in subs]
            if time.monotonic() >= deadline:
                return [
                    (
                        _internal("judge0: poll timeout", wall_ms)
                        if sub["status"]["id"] in PENDING
                        else _result(sub, limits, wall_ms)
                    )
                    for sub in subs
                ]
            await asyncio.sleep(self.poll_interval_s)
