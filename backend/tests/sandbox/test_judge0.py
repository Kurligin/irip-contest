import os
import uuid
from pathlib import Path

import pytest

from app.judging.compare import outputs_match
from app.sandbox.base import Limits, RunResult
from app.sandbox.judge0 import Judge0Sandbox

EVIL = Path(__file__).parent / "evil"
LIMITS = Limits(time_ms=1000, memory_mb=128)

pytestmark = [
    pytest.mark.stand,
    pytest.mark.anyio,
    pytest.mark.skipif(not os.environ.get("JUDGE0_URL"), reason="JUDGE0_URL not set"),
]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def sandbox() -> Judge0Sandbox:
    return Judge0Sandbox(
        os.environ["JUDGE0_URL"], auth_token=os.environ.get("JUDGE0_AUTH_TOKEN", "")
    )


def evil(name: str) -> str:
    return (EVIL / name).read_text()


async def run_one(
    sandbox: Judge0Sandbox, lang: str, name: str, limits: Limits = LIMITS
) -> RunResult:
    [result] = await sandbox.run_many(lang, evil(name), [""], limits)
    return result


async def assert_cpp_sum(sandbox: Judge0Sandbox) -> None:
    runs = await sandbox.run_many("cpp", evil("sum.cpp"), ["1 2", "5 7"], LIMITS)
    assert [r.status for r in runs] == ["ok", "ok"], runs
    assert outputs_match("3", runs[0].stdout)
    assert outputs_match("12", runs[1].stdout)


async def test_cpp_sum(sandbox: Judge0Sandbox) -> None:
    await assert_cpp_sum(sandbox)


async def test_python_tle(sandbox: Judge0Sandbox) -> None:
    result = await run_one(sandbox, "python", "infinite_loop.py", Limits(500, 128))
    assert result.status == "tle", result


async def test_memory_limit(sandbox: Judge0Sandbox) -> None:
    result = await run_one(sandbox, "python", "memory_hog.py", Limits(2000, 64))
    assert result.status == "mle", result


async def test_stand_maximum_limits_accepted(sandbox: Judge0Sandbox) -> None:
    limits = Limits(time_ms=15000, memory_mb=500, output_kb=4095)
    runs = await sandbox.run_many("cpp", evil("sum.cpp"), ["1 2"], limits)
    assert [r.status for r in runs] == ["ok"], runs


async def test_compile_error(sandbox: Judge0Sandbox) -> None:
    result = await run_one(sandbox, "cpp", "syntax_error.cpp")
    assert result.status == "ce", result
    assert result.compile_output


async def test_no_network(sandbox: Judge0Sandbox) -> None:
    result = await run_one(sandbox, "python", "network.py")
    assert result.status != "ok" or "connected" not in result.stdout, result


async def test_output_flood(sandbox: Judge0Sandbox) -> None:
    result = await run_one(sandbox, "python", "output_flood.py")
    assert result.status == "ole", result.status
    assert len(result.stdout) <= 1024 * 1024


async def test_fork_bomb_then_alive(sandbox: Judge0Sandbox) -> None:
    result = await run_one(sandbox, "cpp", "fork_bomb.cpp")
    assert result.status != "ok", result
    await assert_cpp_sum(sandbox)


async def test_cannot_read_other_runs(sandbox: Judge0Sandbox) -> None:
    marker = f"marker-{uuid.uuid4().hex}"
    source = evil("sum.cpp") + f"// {marker}\n"
    [first] = await sandbox.run_many("cpp", source, ["1 2"], LIMITS)
    assert first.status == "ok", first
    result = await run_one(sandbox, "python", "snoop.py")
    assert marker not in result.stdout + result.stderr
