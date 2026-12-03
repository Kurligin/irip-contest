"""The stand's Jobe on everyday programs: verdicts, limits, isolation and
every variant. Run from a container on the network `sandbox`, as
test_jobe_stand.py says."""

import os
import uuid
from pathlib import Path

import pytest

from app.judging.compare import outputs_match
from app.sandbox.base import Limits, RunResult, Sandbox
from app.sandbox.jobe import JobeSandbox
from app.sandbox.langs import VARIANTS

EVIL = Path(__file__).parent / "evil"
LIMITS = Limits(time_ms=1000, memory_mb=128)

pytestmark = [pytest.mark.stand, pytest.mark.anyio]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def jobe_from_env(parallel: int = 1) -> JobeSandbox:
    """Jobe of the stand, as app and worker see it: JOBE_URL and the key in
    JOBE_API_KEY_FILE (compose.yaml mounts it there)."""
    url = os.environ.get("JOBE_URL")
    if not url:
        pytest.skip("JOBE_URL not set")
    key_file = Path(os.environ.get("JOBE_API_KEY_FILE", "/run/jobe-key/api_key"))
    key = key_file.read_text().strip() if key_file.exists() else ""
    return JobeSandbox(url, api_key=key, parallel=parallel)


@pytest.fixture
def sandbox() -> Sandbox:
    return jobe_from_env()


def evil(name: str) -> str:
    return (EVIL / name).read_text()


async def run_one(
    sandbox: Sandbox, lang: str, name: str, limits: Limits = LIMITS
) -> RunResult:
    [result] = await sandbox.run_many(lang, evil(name), [""], limits)
    return result


async def assert_cpp_sum(sandbox: Sandbox) -> None:
    runs = await sandbox.run_many("cpp", evil("sum.cpp"), ["1 2", "5 7"], LIMITS)
    assert [r.status for r in runs] == ["ok", "ok"], runs
    assert outputs_match("3", runs[0].stdout)
    assert outputs_match("12", runs[1].stdout)


async def test_cpp_sum(sandbox: Sandbox) -> None:
    await assert_cpp_sum(sandbox)


async def test_python_tle(sandbox: Sandbox) -> None:
    result = await run_one(sandbox, "python", "infinite_loop.py", Limits(500, 128))
    assert result.status == "tle", result


async def test_memory_limit(sandbox: Sandbox) -> None:
    result = await run_one(sandbox, "python", "memory_hog.py", Limits(2000, 64))
    assert result.status == "mle", result


async def test_stand_maximum_limits_accepted(sandbox: Sandbox) -> None:
    limits = Limits(sandbox.max_time_ms, sandbox.max_memory_mb, output_kb=4095)
    runs = await sandbox.run_many("cpp", evil("sum.cpp"), ["1 2"], limits)
    assert [r.status for r in runs] == ["ok"], runs


async def test_cpp17_has_the_precompiled_header(sandbox: Sandbox) -> None:
    """The image carries bits/stdc++.h precompiled for C++17 (sandbox/jobe/Dockerfile):
    a work that starts with it compiles in ~0.3 s instead of ~1.5 s on every test."""
    # GCC looks for stdc++.h.gch next to the stdc++.h it found, under the multiarch dir
    source = (
        "#include <bits/stdc++.h>\n"
        "int main() { namespace fs = std::filesystem; int n = 0;\n"
        '  for (auto& d : fs::directory_iterator("/usr/include"))\n'
        '    n += fs::exists(d.path() / "c++/14/bits/stdc++.h.gch/gnu++17.gch");\n'
        "  std::cout << n; }\n"
    )
    [run] = await sandbox.run_many("cpp17", source, [""], LIMITS)
    assert (run.status, run.stdout.strip()) == ("ok", "1"), run


async def test_compile_error(sandbox: Sandbox) -> None:
    result = await run_one(sandbox, "cpp", "syntax_error.cpp")
    assert result.status == "ce", result
    assert result.compile_output


async def test_no_network(sandbox: Sandbox) -> None:
    result = await run_one(sandbox, "python", "network.py")
    assert result.status != "ok" or "connected" not in result.stdout, result


async def test_output_flood(sandbox: Sandbox) -> None:
    result = await run_one(sandbox, "python", "output_flood.py")
    assert result.status == "ole", result.status
    assert len(result.stdout) <= 1024 * 1024


async def test_fork_bomb_then_alive(sandbox: Sandbox) -> None:
    result = await run_one(sandbox, "cpp", "fork_bomb.cpp")
    assert result.status != "ok", result
    await assert_cpp_sum(sandbox)


async def test_cannot_read_other_runs(sandbox: Sandbox) -> None:
    marker = f"marker-{uuid.uuid4().hex}"
    source = evil("sum.cpp") + f"// {marker}\n"
    [first] = await sandbox.run_many("cpp", source, ["1 2"], LIMITS)
    assert first.status == "ok", first
    result = await run_one(sandbox, "python", "snoop.py")
    assert marker not in result.stdout + result.stderr


# a + b in each base language; a feature of the newer version where there is one
SUMS = {
    "c": '#include <stdio.h>\nint main(void){int a,b;scanf("%d %d",&a,&b);'
    'printf("%d\\n",a+b);}\n',
    "cpp": "#include <iostream>\nint main(){int a,b;std::cin>>a>>b;"
    "std::cout<<a+b<<std::endl;}\n",
    "python": "a, b = map(int, input().split())\nprint(a + b)\n",
    "go": 'package main\nimport "fmt"\nfunc main(){var a,b int;fmt.Scan(&a,&b);'
    "fmt.Println(a+b)}\n",
    "java": "public class Main{public static void main(String[] x){"
    "var s=new java.util.Scanner(System.in);"
    "System.out.println(s.nextInt()+s.nextInt());}}\n",
}
NEWER = {
    "cpp20": "#include <format>\n#include <iostream>\n"
    'int main(){int a,b;std::cin>>a>>b;std::cout<<std::format("{}\\n",a+b);}\n',
    "cpp23": "#include <print>\n#include <iostream>\n"
    'int main(){int a,b;std::cin>>a>>b;std::println("{}",a+b);}\n',
    "python313": "import sys\nassert sys.version_info[:2] == (3, 13)\n"
    "a, b = map(int, input().split())\nprint(a + b)\n",
}


@pytest.mark.parametrize("key", list(VARIANTS))
async def test_every_variant_runs(sandbox: Sandbox, key: str) -> None:
    source = NEWER.get(key, SUMS[VARIANTS[key].base])
    runs = await sandbox.run_many(key, source, ["1 2", "5 7"], Limits(5000, 256))
    assert [r.status for r in runs] == ["ok", "ok"], runs
    assert outputs_match("12", runs[1].stdout)
