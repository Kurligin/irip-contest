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

    def languages(self) -> list[str]: ...

    async def run_many(
        self, lang: str, source: str, stdins: list[str], limits: Limits
    ) -> list[RunResult]: ...
