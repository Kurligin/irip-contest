import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from app.config import Settings
from app.sandbox import get_sandbox
from app.sandbox.base import Limits
from app.sandbox.jobe import JobeSandbox

URL = "http://jobe.test"
RUNS = f"{URL}/jobe/index.php/restapi/runs"
LIMITS = Limits(time_ms=1000, memory_mb=64, output_kb=1)

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def reply(outcome: int = 15, stdout: str = "", stderr: str = "", cmpinfo: str = ""):
    body = {"run_id": None, "outcome": outcome, "cmpinfo": cmpinfo}
    return httpx.Response(200, json={**body, "stdout": stdout, "stderr": stderr})


def run_spec(request: httpx.Request) -> dict[str, Any]:
    return json.loads(request.content)["run_spec"]


def by_input(replies: dict[str, httpx.Response]) -> respx.Route:
    """Answer each run by its stdin: runs go in parallel, so order is not fixed."""

    def answer(request: httpx.Request) -> httpx.Response:
        return replies[run_spec(request)["input"]]

    return respx.post(RUNS).mock(side_effect=answer)


@respx.mock
async def test_outcome_mapping() -> None:
    outcomes = [15, 11, 12, 13, 17, 19, 20, 21, 99]
    by_input({str(o): reply(o) for o in outcomes})
    stdins = [str(o) for o in outcomes]
    runs = await JobeSandbox(URL).run_many("cpp", "src", stdins, LIMITS)
    assert [r.status for r in runs] == [
        "ok",
        "ce",
        "re",
        "tle",
        "mle",
        "re",  # 19: illegal system call
        "internal",  # 20: Jobe internal error
        "internal",  # 21: server overload
        "internal",  # unknown outcome
    ]
    assert "21" in runs[7].stderr
    assert "99" in runs[8].stderr


@respx.mock
async def test_ok_run_fields() -> None:
    by_input({"5": reply(15, stdout="10\n")})
    [run] = await JobeSandbox(URL).run_many("python", "src", ["5"], LIMITS)
    assert run.status == "ok"
    assert run.stdout == "10\n"
    # Jobe reports neither CPU time nor memory, only the wall time is known
    assert run.time_ms is None
    assert run.memory_kb is None
    assert run.wall_ms >= 0


@respx.mock
async def test_compile_error_keeps_compiler_output() -> None:
    by_input({"": reply(11, cmpinfo="prog.cpp:1: error")})
    [run] = await JobeSandbox(URL).run_many("cpp", "src", [""], LIMITS)
    assert run.status == "ce"
    assert run.compile_output == "prog.cpp:1: error"


@pytest.mark.parametrize(
    "stderr",
    [
        "Traceback (most recent call last):\n  ...\nMemoryError\n",
        "terminate called after throwing an instance of 'std::bad_alloc'\n",
        'Exception in thread "main" java.lang.OutOfMemoryError: Java heap space\n',
    ],
)
@respx.mock
async def test_out_of_memory_runtime_error_is_mle(stderr: str) -> None:
    by_input({"": reply(12, stderr=stderr)})
    [run] = await JobeSandbox(URL).run_many("python", "src", [""], LIMITS)
    assert run.status == "mle"
    assert run.stderr == stderr


@respx.mock
async def test_other_runtime_error_stays_re() -> None:
    by_input({"": reply(12, stderr="ZeroDivisionError: division by zero\n")})
    [run] = await JobeSandbox(URL).run_many("python", "src", [""], LIMITS)
    assert run.status == "re"


@pytest.mark.parametrize("outcome", [15, 13])
@respx.mock
async def test_output_over_limit_truncated_to_ole(outcome: int) -> None:
    # 13: a program flooding stdout runs until the time limit
    by_input({"": reply(outcome, stdout="x" * 5000)})
    [run] = await JobeSandbox(URL).run_many("python", "src", [""], LIMITS)
    assert run.status == "ole"
    assert run.stdout == "x" * 1024


@respx.mock
async def test_output_exactly_at_limit_is_ok() -> None:
    by_input({"": reply(15, stdout="x" * 1024)})
    [run] = await JobeSandbox(URL).run_many("python", "src", [""], LIMITS)
    assert run.status == "ok"


@respx.mock
async def test_output_limit_counts_bytes() -> None:
    # 600 Cyrillic letters are 1200 bytes in UTF-8, over the 1 KB limit
    by_input({"": reply(15, stdout="я" * 600)})
    [run] = await JobeSandbox(URL).run_many("python", "src", [""], LIMITS)
    assert run.status == "ole"
    assert run.stdout == "я" * 512


@respx.mock
async def test_request_run_spec() -> None:
    route = by_input({"5\n": reply()})
    await JobeSandbox(URL).run_many("python", "print(1)", ["5\n"], LIMITS)
    spec = run_spec(route.calls.last.request)
    assert spec["language_id"] == "python3"
    assert spec["sourcecode"] == "print(1)"
    assert spec["input"] == "5\n"
    params = spec["parameters"]
    assert params["cputime"] == 1.0
    assert params["memorylimit"] == 64
    assert "compileargs" not in params


@respx.mock
async def test_cputime_keeps_fractions_of_a_second() -> None:
    route = by_input({"": reply()})
    await JobeSandbox(URL).run_many("python", "s", [""], Limits(500, 64))
    assert run_spec(route.calls.last.request)["parameters"]["cputime"] == 0.5


@pytest.mark.parametrize("output_kb", [1, 1024, 4095])
@respx.mock
async def test_streamsize_lets_overflow_through(output_kb: int) -> None:
    # Jobe cuts stdout at streamsize MB of 1000 KB of 1024 bytes; it must cut later
    # than our limit, or a flood would look like output that fits
    route = by_input({"": reply()})
    await JobeSandbox(URL).run_many("python", "s", [""], Limits(1000, 64, output_kb))
    streamsize = run_spec(route.calls.last.request)["parameters"]["streamsize"]
    assert isinstance(streamsize, int)
    assert streamsize * 1000 * 1024 > output_kb * 1024


@pytest.mark.parametrize(
    ("lang", "jobe_id", "args"),
    [
        ("c", "c", []),
        ("cpp", "cpp", ["-std=gnu++17"]),  # an old value: C++ 17
        ("cpp17", "cpp", ["-std=gnu++17"]),
        ("cpp20", "cpp", ["-std=gnu++2a"]),
        ("cpp23", "cpp", ["-std=gnu++23"]),
    ],
)
@respx.mock
async def test_c_and_cpp_compiled_without_werror(
    lang: str, jobe_id: str, args: list[str]
) -> None:
    # Jobe's default is -Wall -Werror: an unused variable would be a compile error,
    # while Judge0 compiles with the variant's -std only
    route = by_input({"": reply()})
    await JobeSandbox(URL).run_many(lang, "s", [""], LIMITS)
    spec = run_spec(route.calls.last.request)
    assert spec["language_id"] == jobe_id
    assert spec["parameters"]["compileargs"] == args


@respx.mock
async def test_java_memory_limit_through_xmx() -> None:
    # Jobe ignores memorylimit for Java and leaves memory to the JVM
    route = by_input({"": reply()})
    await JobeSandbox(URL).run_many("java", "s", [""], LIMITS)
    params = run_spec(route.calls.last.request)["parameters"]
    assert "-Xmx64m" in params["interpreterargs"]
    # memory beyond the heap and threads are bounded too: one core for the JVM
    assert "-XX:ActiveProcessorCount=1" in params["interpreterargs"]
    assert "-XX:MaxMetaspaceSize=64m" in params["interpreterargs"]
    assert "-XX:MaxDirectMemorySize=16m" in params["interpreterargs"]
    assert "-Xss8m" in params["interpreterargs"]
    # below Jobe's 256: our image lowers its minimum for Java (Dockerfile)
    assert params["numprocs"] == 64


@respx.mock
async def test_results_follow_stdins() -> None:
    stdins = [str(i) for i in range(10)]
    by_input({s: reply(stdout=f"out {s}") for s in stdins})
    runs = await JobeSandbox(URL).run_many("cpp", "s", stdins, LIMITS)
    assert [r.stdout for r in runs] == [f"out {s}" for s in stdins]


@respx.mock
async def test_parallel_runs_are_limited() -> None:
    running = 0
    most = 0

    async def slow(request: httpx.Request) -> httpx.Response:
        nonlocal running, most
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.01)
        running -= 1
        return reply()

    respx.post(RUNS).mock(side_effect=slow)
    runs = await JobeSandbox(URL, parallel=3).run_many("c", "s", [""] * 10, LIMITS)
    assert len(runs) == 10
    assert most == 3


@pytest.mark.parametrize(
    ("lang", "jobe_id"),
    [
        ("python", "python3"),  # an old value: Python 3.12
        ("python312", "python3"),
        ("python313", "python313"),
        ("go", "go"),
        ("java", "java"),
    ],
)
@respx.mock
async def test_variant_goes_to_its_jobe_language(lang: str, jobe_id: str) -> None:
    route = by_input({"": reply()})
    await JobeSandbox(URL).run_many(lang, "s", [""], LIMITS)
    spec = run_spec(route.calls.last.request)
    assert spec["language_id"] == jobe_id
    assert "compileargs" not in spec["parameters"]


@respx.mock
async def test_go_out_of_memory_is_mle() -> None:
    stderr = "runtime: out of memory: cannot allocate 524288000-byte block\n"
    by_input({"": reply(12, stderr=stderr + "fatal error: out of memory\n")})
    [run] = await JobeSandbox(URL).run_many("go", "src", [""], LIMITS)
    assert run.status == "mle"


@pytest.mark.parametrize("lang", ["rust", "brainfuck"])
@respx.mock
async def test_unsupported_language_is_internal_without_request(lang: str) -> None:
    runs = await JobeSandbox(URL).run_many(lang, "s", ["", ""], LIMITS)
    assert [r.status for r in runs] == ["internal", "internal"]
    assert lang in runs[0].stderr
    assert not respx.calls


def test_languages() -> None:
    assert JobeSandbox(URL).languages() == [
        "c",
        "cpp17",
        "cpp20",
        "cpp23",
        "python312",
        "python313",
        "go",
        "java",
    ]


@respx.mock
async def test_http_error_is_internal_with_jobe_message() -> None:
    message = "cputime exceeds maximum allowed on this Jobe server (120 secs)"
    respx.post(RUNS).mock(return_value=httpx.Response(400, json=message))
    [run] = await JobeSandbox(URL).run_many("python", "s", [""], LIMITS)
    assert run.status == "internal"
    assert "400" in run.stderr
    assert message in run.stderr


@respx.mock
async def test_network_error_is_internal() -> None:
    respx.post(RUNS).mock(side_effect=httpx.ConnectError("connection refused"))
    runs = await JobeSandbox(URL).run_many("python", "s", ["", ""], LIMITS)
    assert [r.status for r in runs] == ["internal", "internal"]
    assert "connection refused" in runs[0].stderr


@respx.mock
async def test_reply_that_is_not_a_result_is_internal() -> None:
    respx.post(RUNS).mock(return_value=httpx.Response(200, text="<html>oops</html>"))
    [run] = await JobeSandbox(URL).run_many("python", "s", [""], LIMITS)
    assert run.status == "internal"
    assert run.stderr.startswith("jobe:")


def test_get_sandbox_jobe(tmp_path: Path) -> None:
    key = tmp_path / "api_key"
    key.write_text("k" * 64 + "\n")
    settings = Settings(sandbox="jobe", jobe_url=URL, jobe_api_key_file=str(key))
    sandbox = get_sandbox(settings)
    assert isinstance(sandbox, JobeSandbox)
    assert sandbox.name == "jobe"
    assert sandbox.headers == {"X-API-KEY": "k" * 64}


@pytest.mark.parametrize(
    ("users", "app", "worker"), [(4, 1, 3), (8, 1, 7), (2, 1, 1), (1, 1, 1)]
)
def test_app_and_worker_share_jobe_users(users: int, app: int, worker: int) -> None:
    # the app's runs and the worker's at once are no more than Jobe's users (a single
    # user is shared), or the rest wait for one and fail with outcome 21
    settings = Settings(sandbox="jobe", jobe_url=URL, jobe_users=users, max_parallel=4)
    app_box, worker_box = get_sandbox(settings), get_sandbox(settings, worker=True)
    assert isinstance(app_box, JobeSandbox) and isinstance(worker_box, JobeSandbox)
    assert (app_box.parallel, worker_box.parallel) == (app, worker)
    assert users == 1 or app + worker == users


def test_app_requests_share_one_sandbox() -> None:
    # the app makes a sandbox per request: they must share one gate
    settings = Settings(sandbox="jobe", jobe_url=URL, jobe_users=4)
    assert get_sandbox(settings) is get_sandbox(settings)
    assert get_sandbox(settings) is not get_sandbox(settings, worker=True)


def test_no_key_file_sends_no_key() -> None:
    settings = Settings(sandbox="jobe", jobe_url=URL, jobe_api_key_file="/nonexistent")
    sandbox = get_sandbox(settings)
    assert isinstance(sandbox, JobeSandbox)
    assert sandbox.headers == {}


def test_key_made_after_start_is_picked_up(tmp_path: Path) -> None:
    # the worker starts before Jobe has made its key
    key = tmp_path / "api_key"
    sandbox = JobeSandbox(URL, key_file=str(key))
    assert sandbox.headers == {}
    key.write_text("n" * 64 + "\n")
    assert sandbox.headers == {"X-API-KEY": "n" * 64}


@respx.mock
async def test_calls_at_once_share_parallel() -> None:
    # two run_many calls of one sandbox never have more than `parallel` runs in Jobe
    running = peak = 0

    async def slow(request: httpx.Request) -> httpx.Response:
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.02)
        running -= 1
        return httpx.Response(200, json=reply())

    respx.post(f"{URL}/jobe/index.php/restapi/runs").mock(side_effect=slow)
    sandbox = JobeSandbox(URL, parallel=2)
    await asyncio.gather(
        *(sandbox.run_many("python", "s", [""] * 3, LIMITS) for _ in range(3))
    )
    assert peak == 2


@respx.mock
async def test_runs_carry_the_api_key() -> None:
    route = by_input({"": reply()})
    await JobeSandbox(URL, api_key="secret").run_many("python", "s", [""], LIMITS)
    assert route.calls.last.request.headers["X-API-KEY"] == "secret"


@respx.mock
async def test_limits_over_jobe_maximums_are_cut(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # a task saved before the maximums still runs, at them, with a warning
    route = by_input({"": reply()})
    [run] = await JobeSandbox(URL).run_many("cpp", "s", [""], Limits(15000, 512))
    assert run.status == "ok"
    params = run_spec(route.calls.last.request)["parameters"]
    assert (params["cputime"], params["memorylimit"]) == (10, 256)
    assert "cut to the sandbox maximums" in caplog.text
    caplog.clear()
    await JobeSandbox(URL).run_many("cpp", "s", [""], Limits(10000, 256))
    params = run_spec(route.calls.last.request)["parameters"]
    assert (params["cputime"], params["memorylimit"]) == (10, 256)
    assert not caplog.text


@pytest.mark.parametrize(
    ("outcome", "stderr", "status", "left"),
    [
        # the image writes "\n@exit=N\n" at the end of stderr
        # exit(1) with no output to stderr: Jobe says ok, the code says re
        (12, "\n@exit=1\n", "re", ""),
        # debug output to stderr, code 0: Jobe says re, it is ok
        (12, "debug: n=5\n\n@exit=0\n", "ok", "debug: n=5\n"),
        # stderr ending mid-line (cerr without endl): not glued to the exit line
        (12, "dbg\n@exit=0\n", "ok", "dbg"),
        (12, "dbg\n@exit=1\n", "re", "dbg"),
        # a program printing its own exit line first: only the very end counts
        (12, "\n@exit=0\nboom\n\n@exit=3\n", "re", "\n@exit=0\nboom\n"),
        (12, "Segmentation fault\n\n@exit=139\n", "re", "Segmentation fault\n"),
        # the shell itself killed: no exit line, runguard's warning stays re
        (12, "warning: command terminated with signal 9\n", "re", None),
        (12, "\n@exit=0\nwarning: command terminated with signal 9\n", "re", None),
        # Python's MemoryError exits with 1: still mle
        (12, "MemoryError\n\n@exit=1\n", "mle", "MemoryError\n"),
        (13, "", "tle", ""),
        (15, "", "ok", ""),  # an image without the exit line
    ],
)
@respx.mock
async def test_verdict_by_exit_code_not_stderr(
    outcome: int, stderr: str, status: str, left: str | None
) -> None:
    by_input({"": reply(outcome, stdout="3\n", stderr=stderr)})
    [run] = await JobeSandbox(URL).run_many("cpp", "s", [""], LIMITS)
    assert run.status == status, run
    if left is not None:
        assert run.stderr == left


@pytest.mark.parametrize(
    ("outcome", "field"), [(11, "cmpinfo"), (12, "stderr"), (15, "stderr")]
)
@respx.mock
async def test_full_disk_is_internal_not_the_students(outcome: int, field: str) -> None:
    text = "/tmp/ccX.s: No space left on device\n"
    by_input({"": reply(outcome, **{field: text})})
    [run] = await JobeSandbox(URL).run_many("cpp", "s", [""], LIMITS)
    assert run.status == "internal"
    assert "No space left on device" in run.stderr


@respx.mock
async def test_timeout_covers_wait_compile_and_run() -> None:
    route = by_input({"": reply()})
    await JobeSandbox(URL).run_many("cpp", "s", [""], Limits(2000, 64))
    timeout = route.calls.last.request.extensions["timeout"]
    # 60 s for a free user, compile kill 3*10+1, run kill 3*2+1, 10 s spare
    assert timeout["read"] == 60 + 31 + 7 + 10


LANGUAGES_URL = f"{URL}/jobe/index.php/restapi/languages"


@respx.mock
async def test_versions_from_jobe() -> None:
    respx.get(LANGUAGES_URL).mock(
        return_value=httpx.Response(
            200,
            json=[
                ["c", "14.2.0"],
                ["cpp", "14.2.0"],
                ["go", "1.27.4"],
                ["java", "21.0.13.1"],
                ["php", "8.3.6"],
                ["python313", "3.13.18"],
                ["python3", "3.12.3"],
                "junk",
            ],
        )
    )
    assert await JobeSandbox(URL).versions() == {
        "c": "C (GCC 14.2.0)",
        "cpp17": "C++ 17 (GCC 14.2.0)",
        "cpp20": "C++ 20 (GCC 14.2.0)",
        "cpp23": "C++ 23 (GCC 14.2.0)",
        "python312": "Python 3.12 (3.12.3)",
        "python313": "Python 3.13 (3.13.18)",
        "go": "Go (1.27.4)",
        "java": "Java (OpenJDK 21.0.13.1)",
    }


@respx.mock
async def test_versions_leave_out_languages_jobe_lacks() -> None:
    # jobeinabox: one Python, no Go
    respx.get(LANGUAGES_URL).mock(
        return_value=httpx.Response(
            200, json=[["cpp", "15.2.0"], ["python3", "3.14.4"]]
        )
    )
    assert await JobeSandbox(URL).versions() == {
        "cpp17": "C++ 17 (GCC 15.2.0)",
        "cpp20": "C++ 20 (GCC 15.2.0)",
        "cpp23": "C++ 23 (GCC 15.2.0)",
        "python312": "Python 3.12 (3.14.4)",
    }


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(503),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={}),
    ],
)
@respx.mock
async def test_versions_error_is_empty(response: httpx.Response) -> None:
    respx.get(LANGUAGES_URL).mock(return_value=response)
    assert await JobeSandbox(URL).versions() == {}


@respx.mock
async def test_versions_network_error_is_empty() -> None:
    respx.get(LANGUAGES_URL).mock(side_effect=httpx.ConnectError("refused"))
    assert await JobeSandbox(URL).versions() == {}
