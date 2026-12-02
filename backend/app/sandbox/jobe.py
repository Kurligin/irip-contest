"""Jobe, the sandbox of the Moodle CodeRunner plugin (github.com/trampgeek/jobe).

What differs from Judge0 and shows in the results:
- one request per run, no batches; runs go in parallel, at most `parallel` at once;
- Jobe reports neither CPU time nor memory: time_ms and memory_kb are None;
- the verdict of a run is its exit code, not its stderr (Jobe's own rule): our image
  appends the code of the run's shell as a last stderr line "@exit=N" (Dockerfile), we
  take it and cut it off; a program writing to stderr (debug output) with code 0 is ok;
- the memory limit is an rlimit, a program over it just fails to allocate, so a runtime
  error with an out-of-memory message is taken as mle;
- C and C++ are compiled with the variant's -std only, as in Judge0: Jobe's default
  -Werror would turn every warning (an unused variable) into a compile error;
- our Jobe image (sandbox/jobe) has one GCC: C++ variants differ only by their -std;
  Python 3.12 and 3.13 are two Jobe languages, python3 and python313;
- a run needs the API key (X-API-KEY), made by the Jobe container at its start and
  read from its file on every call, so a key made after our start is picked up;
- `parallel` caps the runs of one JobeSandbox, across all its calls: the app and the
  worker each share their part of the Jobe users (app/sandbox/__init__.py);
- a task gets at most MAX_MEMORY_MB, JOBE_USERS runs of it fit the container, and at
  most MAX_TIME_MS: a run holds its Jobe user until 3x its CPU time; tasks saved before
  these limits get them anyway, with a warning;
- a full tmpfs ("No space left on device") is the sandbox's fault, not the student's:
  internal.
"""

import asyncio
import dataclasses
import logging
import re
import time
from pathlib import Path
from typing import Any

import httpx

from app.sandbox.base import Limits, RunResult, RunStatus
from app.sandbox.langs import ALIASES, VARIANTS, Variant

log = logging.getLogger(__name__)

RUNS_PATH = "/jobe/index.php/restapi/runs"
LANGUAGES_PATH = "/jobe/index.php/restapi/languages"
# Jobe gives bare numbers; versions are named as Judge0 does: "GCC 9.2.0", "OpenJDK 13"
VERSION_LABELS = {"c": "GCC {}", "cpp": "GCC {}", "java": "OpenJDK {}"}
OUTCOMES: dict[int, RunStatus] = {
    15: "ok",
    11: "ce",
    12: "re",
    13: "tle",
    17: "mle",
    19: "re",  # illegal system call
}
OUTCOME_TEXT = {20: "internal error", 21: "server overloaded"}
# the exit code of the run's shell, appended to stderr by our image (Dockerfile); the
# last one counts: a program may print its own before it
EXIT_LINE = re.compile(r"^@exit=(\d+)\n?", re.MULTILINE)
# runguard: the run's shell itself got a signal (a program killing its parent)
SIGNALED = "terminated with signal"
NO_SPACE = "No space left on device"
OUT_OF_MEMORY = (
    "MemoryError",
    "std::bad_alloc",
    "java.lang.OutOfMemoryError",
    "runtime: out of memory",  # Go
)
# Jobe's own Java flags, then ours: the JVM sees one core (as many threads as one
# core needs) and its memory beyond the heap is capped; -Xmx is added with our limit.
# Jobe sets no memory limit for Java, so these flags are the only bound.
JAVA_ARGS = [
    "-Xrs",
    "-Xss8m",
    "-XX:ActiveProcessorCount=1",
    "-XX:MaxMetaspaceSize=64m",
    "-XX:CompressedClassSpaceSize=32m",
    "-XX:ReservedCodeCacheSize=32m",
    "-XX:MaxDirectMemorySize=16m",
]
# Processes and threads of one Java run (and javac): Jobe's minimum of 256 is lowered
# to this in our image (Dockerfile); the JVM on one core starts about 20 threads
JAVA_NUMPROCS = 64
# Jobe runs as many jobs as it has users (JOBE_USERS in compose.yaml, 4 = the stand's
# cores); the rest wait up to JOBE_WAIT_S for a free one and then fail with outcome 21
JOBE_WAIT_S = 60  # jobe_wait_timeout in sandbox/jobe/Jobe.php
# Jobe's patched limits (sandbox/jobe/Dockerfile): a compilation gets at least this much
# CPU, and a run is killed after 3x its CPU time + 1 s of wall time
COMPILE_CPU_S = 10
# A task's memory limit at most: JOBE_USERS runs of it plus the container's tmpfs and
# Apache fit its mem_limit (compose.yaml)
MAX_MEMORY_MB = 256
# A task's time limit at most: a run holds its Jobe user (of JOBE_USERS) up to its kill
# time, 3x this + 1 s per test
MAX_TIME_MS = 10_000


def _kill_s(cpu_s: float) -> float:
    return 3 * cpu_s + 1


def _internal(message: str, wall_ms: int) -> RunResult:
    return RunResult("internal", "", message, "", None, None, wall_ms)


def _parameters(v: Variant, limits: Limits) -> dict[str, Any]:
    params: dict[str, Any] = {
        "cputime": limits.time_ms / 1000,
        "memorylimit": limits.memory_mb,
        # Jobe cuts stdout at streamsize MB of 1000 KB; one MB more than our limit,
        # so an overflow comes back and becomes ole
        "streamsize": limits.output_kb // 1000 + 1,
    }
    if v.base in ("c", "cpp"):
        params["compileargs"] = list(v.flags)
    if v.base == "java":
        # Jobe ignores memorylimit for Java and leaves memory to the JVM
        params["interpreterargs"] = [*JAVA_ARGS, f"-Xmx{limits.memory_mb}m"]
        params["numprocs"] = JAVA_NUMPROCS
    return params


def _result(reply: dict[str, Any], limits: Limits, wall_ms: int) -> RunResult:
    outcome = reply["outcome"]
    stderr = reply.get("stderr") or ""
    cmpinfo = reply.get("cmpinfo") or ""
    if outcome not in OUTCOMES:
        text = OUTCOME_TEXT.get(outcome, "unknown outcome")
        return _internal(f"jobe: {text} (outcome {outcome})\n{stderr}", wall_ms)
    exits = list(EXIT_LINE.finditer(stderr))
    if exits:
        stderr = stderr[: exits[-1].start()] + stderr[exits[-1].end() :]
    if NO_SPACE in stderr or NO_SPACE in cmpinfo:
        return _internal(
            f"jobe: the sandbox's disk is full\n{cmpinfo}{stderr}", wall_ms
        )
    status = OUTCOMES[outcome]
    # Jobe's ok/re is by stderr; without the exit line (its shell was killed) it stays
    if status in ("ok", "re") and exits:
        code = int(exits[-1].group(1))
        status = "ok" if code == 0 and SIGNALED not in stderr else "re"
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
        compile_output=cmpinfo,
        time_ms=None,
        memory_kb=None,
        wall_ms=wall_ms,
    )


class JobeSandbox:
    name = "jobe"
    max_memory_mb = MAX_MEMORY_MB
    max_time_ms = MAX_TIME_MS

    def __init__(
        self, base_url: str, api_key: str = "", parallel: int = 1, key_file: str = ""
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.key_file = key_file
        self.parallel = parallel
        # one gate for every call: concurrent run_many calls share `parallel` runs
        self.gate = asyncio.Semaphore(parallel)

    @property
    def headers(self) -> dict[str, str]:
        key = self.api_key
        if not key and self.key_file:
            try:
                key = Path(self.key_file).read_text().strip()
            except OSError:
                key = ""  # Jobe has not made it yet: runs get 403 -> internal
        return {"X-API-KEY": key} if key else {}

    def languages(self) -> list[str]:
        return [k for k, v in VARIANTS.items() if v.jobe_id]

    async def versions(self) -> dict[str, str]:
        """Variant -> its name with Jobe's version: "C++ 20 (GCC 14.2.0)", only the
        variants whose language Jobe has; {} when it does not answer."""
        try:
            async with httpx.AsyncClient(base_url=self.base_url, timeout=10) as client:
                response = await client.get(LANGUAGES_PATH)
                response.raise_for_status()
                reply = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("jobe: no language versions: %r", exc)
            return {}
        found = {
            str(item[0]): str(item[1])
            for item in (reply if isinstance(reply, list) else [])
            if isinstance(item, list) and len(item) == 2
        }
        labels = {
            key: VERSION_LABELS.get(v.base, "{}").format(found[v.jobe_id])
            for key, v in VARIANTS.items()
            if v.jobe_id in found
        }
        return {
            key: f"{VARIANTS[key].title} ({label})" for key, label in labels.items()
        }

    async def run_many(
        self, lang: str, source: str, stdins: list[str], limits: Limits
    ) -> list[RunResult]:
        v = VARIANTS.get(ALIASES.get(lang, lang))
        if v is None or not v.jobe_id:
            message = (
                f"jobe: language {lang!r} is not supported,"
                f" Jobe runs {', '.join(self.languages())}"
            )
            return [_internal(message, 0) for _ in stdins]
        if limits.memory_mb > MAX_MEMORY_MB or limits.time_ms > MAX_TIME_MS:
            # a task saved before these maximums (teacher.py refuses new ones)
            log.warning(
                "jobe: limits %s ms, %s MB cut to the sandbox maximums %s ms, %s MB",
                limits.time_ms,
                limits.memory_mb,
                MAX_TIME_MS,
                MAX_MEMORY_MB,
            )
            limits = dataclasses.replace(
                limits,
                time_ms=min(limits.time_ms, MAX_TIME_MS),
                memory_mb=min(limits.memory_mb, MAX_MEMORY_MB),
            )
        # the longest a request takes: waiting for a free Jobe user, the compilation
        # and the run, each to its kill time
        cpu_s = limits.time_ms / 1000
        timeout = JOBE_WAIT_S + _kill_s(max(cpu_s, COMPILE_CPU_S)) + _kill_s(cpu_s) + 10
        async with httpx.AsyncClient(
            base_url=self.base_url, headers=self.headers, timeout=timeout
        ) as client:

            async def one(stdin: str) -> RunResult:
                async with self.gate:
                    return await self._run(client, v, source, stdin, limits)

            return list(await asyncio.gather(*(one(stdin) for stdin in stdins)))

    async def _run(
        self,
        client: httpx.AsyncClient,
        v: Variant,
        source: str,
        stdin: str,
        limits: Limits,
    ) -> RunResult:
        spec = {
            "language_id": v.jobe_id,
            "sourcecode": source,
            "input": stdin,
            "parameters": _parameters(v, limits),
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
