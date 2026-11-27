"""Jobe, the sandbox of the Moodle CodeRunner plugin (github.com/trampgeek/jobe).

What differs from Judge0 and shows in the results:
- one request per run, no batches; runs go in parallel, at most `parallel` at once;
- Jobe reports neither CPU time nor memory: time_ms and memory_kb are None;
- any output to stderr makes a run a runtime error, even with the right answer;
- the memory limit is an rlimit, a program over it just fails to allocate, so a runtime
  error with an out-of-memory message is taken as mle;
- C and C++ are compiled with no flags, as in Judge0: Jobe's default -Werror would turn
  every warning (an unused variable) into a compile error.
"""

import asyncio
import logging
import time
from typing import Any

import httpx

from app.sandbox.base import Limits, RunResult, RunStatus

log = logging.getLogger(__name__)

RUNS_PATH = "/jobe/index.php/restapi/runs"
LANGUAGES_PATH = "/jobe/index.php/restapi/languages"
# our language -> Jobe language_id; Jobe has no Go and no Rust
LANGUAGES = {"c": "c", "cpp": "cpp", "python": "python3", "java": "java"}
# labels as Judge0 has them: "Python (3.8.1)", "C++ (GCC 9.2.0)"
VERSION_LABELS = {
    "c": "C (GCC {})",
    "cpp": "C++ (GCC {})",
    "python": "Python ({})",
    "java": "Java (OpenJDK {})",
}
OUTCOMES: dict[int, RunStatus] = {
    15: "ok",
    11: "ce",
    12: "re",
    13: "tle",
    17: "mle",
    19: "re",  # illegal system call
}
OUTCOME_TEXT = {20: "internal error", 21: "server overloaded"}
OUT_OF_MEMORY = ("MemoryError", "std::bad_alloc", "java.lang.OutOfMemoryError")
# Jobe's own Java flags; -Xmx is added with our memory limit
JAVA_ARGS = ["-Xrs", "-Xss8m"]
# Jobe runs as many jobs as it has users (16 in jobeinabox); the rest wait up to 10 s
# and then fail with outcome 21
PARALLEL = 4


def _internal(message: str, wall_ms: int) -> RunResult:
    return RunResult("internal", "", message, "", None, None, wall_ms)


def _parameters(lang: str, limits: Limits) -> dict[str, Any]:
    params: dict[str, Any] = {
        "cputime": limits.time_ms / 1000,
        "memorylimit": limits.memory_mb,
        # Jobe cuts stdout at streamsize MB of 1000 KB; one MB more than our limit,
        # so an overflow comes back and becomes ole
        "streamsize": limits.output_kb // 1000 + 1,
    }
    if lang in ("c", "cpp"):
        params["compileargs"] = []
    if lang == "java":
        # Jobe ignores memorylimit for Java and leaves memory to the JVM
        params["interpreterargs"] = [*JAVA_ARGS, f"-Xmx{limits.memory_mb}m"]
    return params


def _result(reply: dict[str, Any], limits: Limits, wall_ms: int) -> RunResult:
    outcome = reply["outcome"]
    stderr = reply.get("stderr") or ""
    if outcome not in OUTCOMES:
        text = OUTCOME_TEXT.get(outcome, "unknown outcome")
        return _internal(f"jobe: {text} (outcome {outcome})\n{stderr}", wall_ms)
    status = OUTCOMES[outcome]
    if status == "re" and any(marker in stderr for marker in OUT_OF_MEMORY):
        status = "mle"
    stdout = (reply.get("stdout") or "").encode()
    if len(stdout) > limits.output_kb * 1024:
        stdout = stdout[: limits.output_kb * 1024]
        status = "ole"
    return RunResult(
        status=status,
        stdout=stdout.decode(errors="replace"),
        stderr=stderr,
        compile_output=reply.get("cmpinfo") or "",
        time_ms=None,
        memory_kb=None,
        wall_ms=wall_ms,
    )


class JobeSandbox:
    name = "jobe"

    def __init__(self, base_url: str, parallel: int = PARALLEL) -> None:
        self.base_url = base_url.rstrip("/")
        self.parallel = parallel

    def languages(self) -> list[str]:
        return list(LANGUAGES)

    async def versions(self) -> dict[str, str]:
        """Language -> label with the version, as Judge0 names them:
        "Python (3.14.4)". Jobe gives only the numbers; {} when it does not answer."""
        ours = {jobe_id: lang for lang, jobe_id in LANGUAGES.items()}
        try:
            async with httpx.AsyncClient(base_url=self.base_url, timeout=10) as client:
                response = await client.get(LANGUAGES_PATH)
                response.raise_for_status()
                reply = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("jobe: no language versions: %r", exc)
            return {}
        versions = {}
        for item in reply if isinstance(reply, list) else []:
            if isinstance(item, list) and len(item) == 2 and item[0] in ours:
                lang = ours[item[0]]
                versions[lang] = VERSION_LABELS[lang].format(item[1])
        return versions

    async def run_many(
        self, lang: str, source: str, stdins: list[str], limits: Limits
    ) -> list[RunResult]:
        if lang not in LANGUAGES:
            message = (
                f"jobe: language {lang!r} is not supported,"
                f" Jobe runs {', '.join(LANGUAGES)}"
            )
            return [_internal(message, 0) for _ in stdins]
        gate = asyncio.Semaphore(self.parallel)
        # Jobe kills a run after twice its CPU time; compiling and waiting for a free
        # Jobe user come on top
        timeout = 2 * limits.time_ms / 1000 + 60
        async with httpx.AsyncClient(base_url=self.base_url, timeout=timeout) as client:

            async def one(stdin: str) -> RunResult:
                async with gate:
                    return await self._run(client, lang, source, stdin, limits)

            return list(await asyncio.gather(*(one(stdin) for stdin in stdins)))

    async def _run(
        self,
        client: httpx.AsyncClient,
        lang: str,
        source: str,
        stdin: str,
        limits: Limits,
    ) -> RunResult:
        spec = {
            "language_id": LANGUAGES[lang],
            "sourcecode": source,
            "input": stdin,
            "parameters": _parameters(lang, limits),
        }
        started = time.monotonic()
        try:
            response = await client.post(RUNS_PATH, json={"run_spec": spec})
            wall_ms = round((time.monotonic() - started) * 1000)
            if response.status_code != 200:
                message = f"jobe: HTTP {response.status_code}: {response.text}"
                return _internal(message, wall_ms)
            return _result(response.json(), limits, wall_ms)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            wall_ms = round((time.monotonic() - started) * 1000)
            return _internal(f"jobe: {exc!r}", wall_ms)
