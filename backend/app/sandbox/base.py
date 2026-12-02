from dataclasses import dataclass
from typing import Literal, Protocol

RunStatus = Literal["ok", "tle", "mle", "re", "ce", "ole", "internal"]


@dataclass(frozen=True)
class Limits:
    time_ms: int
    memory_mb: int
    output_kb: int = 1024


@dataclass(frozen=True)
class RunResult:
    status: RunStatus
    stdout: str
    stderr: str
    compile_output: str
    time_ms: int | None
    memory_kb: int | None
    wall_ms: int


class SandboxUnavailable(Exception):
    """The sandbox failed (internal error, timeout): retry later."""


class Sandbox(Protocol):
    name: str
    max_memory_mb: int  # a task's memory limit at most
    max_time_ms: int  # and its time limit

    def languages(self) -> list[str]: ...

    async def versions(self) -> dict[str, str]:
        """Language -> label with its version, "Python (3.8.1)"; {} when the sandbox
        does not answer."""
        ...

    async def run_many(
        self, lang: str, source: str, stdins: list[str], limits: Limits
    ) -> list[RunResult]: ...
