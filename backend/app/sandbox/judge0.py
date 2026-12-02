import asyncio
import base64
import logging
import re
import time
from typing import Any

import httpx

from app.sandbox.base import Limits, RunResult, RunStatus
from app.sandbox.langs import VARIANTS, label, variant

log = logging.getLogger(__name__)

BATCH_SIZE = 20  # Judge0 max_submission_batch_size
POLL_FIELDS = "token,status"
FIELDS = "token,status,stdout,stderr,compile_output,time,memory,exit_signal"
IN_QUEUE, PROCESSING = 1, 2
PENDING = {IN_QUEUE, PROCESSING}
SIGKILL = 9
# maximums of the stand's Judge0 (GET /config_info); a larger limit is rejected there
MAX_CPU_S = 15
MAX_WALL_S = 20
MAX_MEMORY_KB = 512000
MAX_FILE_KB = 4096
# "C++ (GCC 9.2.0)" -> "GCC 9.2.0"
IN_PARENS = re.compile(r"\((.+)\)\s*$")


def _b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def _decode(value: str | None) -> bytes:
    return base64.b64decode(value) if value else b""


def _text(raw: bytes) -> str:
    return raw.decode(errors="replace")


def _check(limits: Limits) -> None:
    if limits.time_ms > MAX_CPU_S * 1000:
        raise ValueError(
            f"time limit {limits.time_ms} ms is over the sandbox maximum {MAX_CPU_S} s"
        )
    if limits.memory_mb * 1024 > MAX_MEMORY_KB:
        raise ValueError(
            f"memory limit {limits.memory_mb} MB is over the sandbox maximum"
            f" {MAX_MEMORY_KB // 1024} MB"
        )
    if limits.output_kb + 1 > MAX_FILE_KB:
        raise ValueError(
            f"output limit {limits.output_kb} KB is over the sandbox maximum"
            f" {MAX_FILE_KB - 1} KB"
        )


def _wall_s(limits: Limits) -> float:
    return min(max(limits.time_ms * 3, 2000), MAX_WALL_S * 1000) / 1000


def _status(status_id: int) -> RunStatus:
    if status_id == 3:
        return "ok"
    if status_id == 5:
        return "tle"
    if status_id == 6:
        return "ce"
    if status_id == 8:  # SIGXFSZ: wrote past max_file_size
        return "ole"
    if 7 <= status_id <= 12:
        return "re"
    return "internal"


def _internal(message: str, wall_ms: int) -> RunResult:
    return RunResult("internal", "", message, "", None, None, wall_ms)


def _result(sub: dict[str, Any], limits: Limits, wall_ms: int) -> RunResult:
    status = _status(sub["status"]["id"])
    memory_kb = sub.get("memory")
    stderr = _text(_decode(sub.get("stderr")))
    # Judge0 has no MLE status: a run killed near its memory limit reports re
    if status == "re" and (
        (memory_kb or 0) >= limits.memory_mb * 1024 * 0.95
        or sub.get("exit_signal") == SIGKILL
        or "MemoryError" in stderr
    ):
        status = "mle"
    stdout = _decode(sub.get("stdout"))
    if len(stdout) > limits.output_kb * 1024:
        stdout = stdout[: limits.output_kb * 1024]
        status = "ole"
    seconds = sub.get("time")
    return RunResult(
        status=status,
        stdout=_text(stdout),
        stderr=stderr,
        compile_output=_text(_decode(sub.get("compile_output"))),
        time_ms=round(float(seconds) * 1000) if seconds is not None else None,
        memory_kb=memory_kb,
        wall_ms=wall_ms,
    )


class Judge0Sandbox:
    name = "judge0"
    max_memory_mb = MAX_MEMORY_KB // 1024
    max_time_ms = MAX_CPU_S * 1000

    def __init__(
        self,
        base_url: str,
        auth_token: str = "",
        poll_timeout_s: float = 60.0,
        poll_interval_s: float = 0.5,
        batch_timeout_s: float = 600.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.headers = {"X-Auth-Token": auth_token} if auth_token else {}
        self.poll_timeout_s = poll_timeout_s
        self.poll_interval_s = poll_interval_s
        self.batch_timeout_s = batch_timeout_s

    def languages(self) -> list[str]:
        return [k for k, v in VARIANTS.items() if v.judge0_id]

    async def versions(self) -> dict[str, str]:
        """Variant -> its name with the version Judge0 reports: "C++ 20 (GCC 9.2.0)".
        Variants whose id Judge0 does not have are left out."""
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url, headers=self.headers, timeout=10
            ) as client:
                response = await client.get("/languages")
                response.raise_for_status()
                reply = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("judge0: no language versions: %r", exc)
            return {}
        names = {
            item["id"]: str(item["name"])
            for item in (reply if isinstance(reply, list) else [])
            if isinstance(item, dict)
            and isinstance(item.get("id"), int)
            and item.get("name")
        }
        versions = {}
        for key, v in VARIANTS.items():
            if v.judge0_id in names:
                found = IN_PARENS.search(names[v.judge0_id])
                versions[key] = label(key, found[1] if found else v.compiler)
        missing = [k for k in self.languages() if names and k not in versions]
        if missing:
            log.warning("judge0: no language ids for %s", ", ".join(missing))
        return versions

    async def run_many(
        self, lang: str, source: str, stdins: list[str], limits: Limits
    ) -> list[RunResult]:
        _check(limits)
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
        v = variant(lang)
        if v.judge0_id is None:
            raise ValueError(f"{v.name} is not in Judge0 CE 1.13.1")
        options = {"compiler_options": " ".join(v.flags)} if v.flags else {}
        submissions = [
            {
                "language_id": v.judge0_id,
                **options,
                "source_code": _b64(source),
                "stdin": _b64(stdin),
                "cpu_time_limit": limits.time_ms / 1000,
                "memory_limit": limits.memory_mb * 1024,
                # one KB over our limit, so an overflow shows up and becomes ole
                "max_file_size": limits.output_kb + 1,
                "wall_time_limit": _wall_s(limits),
            }
            for stdin in stdins
        ]
        response = await client.post(
            "/submissions/batch",
            params={"base64_encoded": "true"},
            json={"submissions": submissions},
        )
        response.raise_for_status()
        items = response.json()
        tokens = [item.get("token") for item in items]
        # poll timeout runs from leaving the queue: a long queue is not a hang
        running_since: dict[str, float] = {}
        live = [t for t in tokens if t]
        finished: list[str] = []
        timeouts: dict[str, str] = {}
        while live:
            response = await client.get(
                "/submissions/batch",
                params={"tokens": ",".join(live), "fields": POLL_FIELDS},
            )
            response.raise_for_status()
            now = time.monotonic()
            still: list[str] = []
            for token, sub in zip(live, response.json()["submissions"], strict=True):
                status_id = sub["status"]["id"]
                if status_id not in PENDING:
                    finished.append(token)
                    continue
                if status_id != IN_QUEUE:
                    running_since.setdefault(token, now)
                if now - started >= self.batch_timeout_s:
                    timeouts[token] = "judge0: batch timeout"
                elif now - running_since.get(token, now) >= self.poll_timeout_s:
                    timeouts[token] = "judge0: poll timeout"
                else:
                    still.append(token)
            live = still
            if live:
                await asyncio.sleep(self.poll_interval_s)
        full: dict[str, dict[str, Any]] = {}
        if finished:
            response = await client.get(
                "/submissions/batch",
                params={
                    "tokens": ",".join(finished),
                    "base64_encoded": "true",
                    "fields": FIELDS,
                },
            )
            response.raise_for_status()
            subs = response.json()["submissions"]
            full = dict(zip(finished, subs, strict=True))
        wall_ms = round((time.monotonic() - started) * 1000)
        return [
            (
                _result(full[token], limits, wall_ms)
                if token in full
                else _internal(
                    timeouts.get(token) or f"judge0 rejected the submission: {item}",
                    wall_ms,
                )
            )
            for token, item in zip(tokens, items, strict=True)
        ]
