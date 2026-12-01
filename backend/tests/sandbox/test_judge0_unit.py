import base64
import json
from typing import Any

import httpx
import pytest
import respx

from app.config import Settings
from app.sandbox import get_sandbox
from app.sandbox.base import Limits
from app.sandbox.judge0 import Judge0Sandbox

URL = "http://judge0.test"
LIMITS = Limits(time_ms=1000, memory_mb=64, output_kb=1)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def done(status_id: int, stdout: str = "", memory: int = 1000, **extra: Any) -> dict:
    return {
        "status": {"id": status_id, "description": "x"},
        "stdout": b64(stdout) if stdout else None,
        "stderr": None,
        "compile_output": None,
        "time": "0.01",
        "memory": memory,
        **extra,
    }


def mock_judge0(results: list[dict]) -> respx.Route:
    tokens = [f"t{i}" for i in range(len(results))]
    respx.post(f"{URL}/submissions/batch").mock(
        return_value=httpx.Response(201, json=[{"token": t} for t in tokens])
    )
    return respx.get(f"{URL}/submissions/batch").mock(
        return_value=httpx.Response(200, json={"submissions": results})
    )


@pytest.mark.anyio
@respx.mock
async def test_status_mapping() -> None:
    results = [done(3, "3\n"), done(5), done(6, compile_output=b64("err")), done(7)]
    results += [done(11), done(12), done(13), done(14), done(11, memory=64 * 1024)]
    results += [done(8), done(11, memory=62259), done(11, memory=62300)]
    results += [done(12, exit_signal=9), done(11, stderr=b64("MemoryError\n"))]
    mock_judge0(results)
    runs = await Judge0Sandbox(URL).run_many("cpp", "src", ["x"] * len(results), LIMITS)
    assert [r.status for r in runs] == [
        "ok",
        "tle",
        "ce",
        "re",
        "re",
        "re",
        "internal",
        "internal",
        "mle",
        "ole",
        "re",
        "mle",
        "mle",
        "mle",
    ]
    assert runs[0].stdout == "3\n"
    assert runs[0].time_ms == 10
    assert runs[2].compile_output == "err"


@pytest.mark.anyio
@respx.mock
async def test_request_is_base64_with_limits() -> None:
    mock_judge0([done(3)])
    await Judge0Sandbox(URL).run_many("python", "print(1)", ["5"], LIMITS)
    request = respx.calls[0].request
    assert request.url.params["base64_encoded"] == "true"
    sub = json.loads(request.content)["submissions"][0]
    assert sub["language_id"] == 71
    assert base64.b64decode(sub["source_code"]).decode() == "print(1)"
    assert base64.b64decode(sub["stdin"]).decode() == "5"
    assert sub["cpu_time_limit"] == 1.0
    assert sub["memory_limit"] == 64 * 1024
    assert sub["max_file_size"] == 2
    assert sub["wall_time_limit"] == 3.0
    assert "X-Auth-Token" not in request.headers
    assert "compiler_options" not in sub


@pytest.mark.parametrize(
    ("lang", "options"),
    [("cpp", "-std=gnu++17"), ("cpp17", "-std=gnu++17"), ("cpp20", "-std=gnu++2a")],
)
@pytest.mark.anyio
@respx.mock
async def test_cpp_variant_goes_with_its_standard(lang: str, options: str) -> None:
    mock_judge0([done(3)])
    await Judge0Sandbox(URL).run_many(lang, "int main(){}", [""], LIMITS)
    sub = json.loads(respx.calls[0].request.content)["submissions"][0]
    assert sub["language_id"] == 54
    assert sub["compiler_options"] == options


@pytest.mark.anyio
@respx.mock
async def test_output_truncated_to_ole() -> None:
    mock_judge0([done(3, "x" * 5000)])
    [run] = await Judge0Sandbox(URL).run_many("python", "s", [""], LIMITS)
    assert run.status == "ole"
    assert len(run.stdout) == 1024


@pytest.mark.anyio
@respx.mock
async def test_auth_token_header() -> None:
    mock_judge0([done(3)])
    await Judge0Sandbox(URL, auth_token="secret").run_many("c", "s", [""], LIMITS)
    assert all(c.request.headers["X-Auth-Token"] == "secret" for c in respx.calls)


@pytest.mark.anyio
@respx.mock
async def test_batches_of_twenty() -> None:
    respx.post(f"{URL}/submissions/batch").mock(
        side_effect=lambda req: httpx.Response(
            201,
            json=[{"token": "t"} for _ in json.loads(req.content)["submissions"]],
        )
    )
    respx.get(f"{URL}/submissions/batch").mock(
        side_effect=lambda req: httpx.Response(
            200,
            json={"submissions": [done(3)] * len(req.url.params["tokens"].split(","))},
        )
    )
    runs = await Judge0Sandbox(URL).run_many("go", "s", [""] * 25, LIMITS)
    assert len(runs) == 25
    assert all(r.status == "ok" for r in runs)


@pytest.mark.anyio
@respx.mock
async def test_poll_timeout_is_internal() -> None:
    mock_judge0([{**done(3), "status": {"id": 2, "description": "Processing"}}])
    sandbox = Judge0Sandbox(URL, poll_timeout_s=0.01, poll_interval_s=0.005)
    [run] = await sandbox.run_many("java", "s", [""], LIMITS)
    assert run.status == "internal"


@pytest.mark.anyio
@respx.mock
async def test_http_error_is_internal() -> None:
    respx.post(f"{URL}/submissions/batch").mock(return_value=httpx.Response(503))
    [run] = await Judge0Sandbox(URL).run_many("rust", "s", [""], LIMITS)
    assert run.status == "internal"


@pytest.mark.parametrize(
    ("time_ms", "wall_s"), [(100, 2.0), (1000, 3.0), (5000, 15.0), (15000, 20.0)]
)
@pytest.mark.anyio
@respx.mock
async def test_wall_time_limit(time_ms: int, wall_s: float) -> None:
    mock_judge0([done(3)])
    await Judge0Sandbox(URL).run_many("c", "s", [""], Limits(time_ms, 64))
    sub = json.loads(respx.calls[0].request.content)["submissions"][0]
    assert sub["wall_time_limit"] == wall_s


@pytest.mark.parametrize(
    ("limits", "field"),
    [
        (Limits(time_ms=15001, memory_mb=64), "time"),
        (Limits(time_ms=1000, memory_mb=501), "memory"),
        (Limits(time_ms=1000, memory_mb=64, output_kb=4096), "output"),
    ],
)
@pytest.mark.anyio
@respx.mock
async def test_limits_over_stand_max_rejected_before_sending(
    limits: Limits, field: str
) -> None:
    with pytest.raises(ValueError, match=field):
        await Judge0Sandbox(URL).run_many("c", "s", [""], limits)
    assert not respx.calls


@pytest.mark.anyio
@respx.mock
async def test_rejected_batch_item_is_internal_with_judge0_error() -> None:
    respx.post(f"{URL}/submissions/batch").mock(
        return_value=httpx.Response(
            201,
            json=[{"token": "t0"}, {"memory_limit": ["must be at most 512000"]}],
        )
    )
    get = respx.get(f"{URL}/submissions/batch").mock(
        return_value=httpx.Response(200, json={"submissions": [done(3, "1")]})
    )
    runs = await Judge0Sandbox(URL).run_many("c", "s", ["a", "b"], LIMITS)
    assert [r.status for r in runs] == ["ok", "internal"]
    assert "must be at most 512000" in runs[1].stderr
    assert "KeyError" not in runs[1].stderr
    assert all(c.request.url.params["tokens"] == "t0" for c in get.calls)


def sequence(*statuses: int) -> list[dict]:
    """Poll replies: one submission going through the given status ids."""
    return [
        {"submissions": [{"token": "t0", "status": {"id": s, "description": "x"}}]}
        for s in statuses
    ]


def mock_polls(polls: list[dict], final: dict) -> respx.Route:
    replies = iter(polls)

    def reply(request: httpx.Request) -> httpx.Response:
        if request.url.params["fields"] == "token,status":
            return httpx.Response(200, json=next(replies, polls[-1]))
        return httpx.Response(200, json={"submissions": [final]})

    respx.post(f"{URL}/submissions/batch").mock(
        return_value=httpx.Response(201, json=[{"token": "t0"}])
    )
    return respx.get(f"{URL}/submissions/batch").mock(side_effect=reply)


@pytest.mark.anyio
@respx.mock
async def test_polls_status_only_then_fetches_full_once() -> None:
    get = mock_polls(sequence(1, 2, 3), done(3, "42"))
    sandbox = Judge0Sandbox(URL, poll_interval_s=0)
    [run] = await sandbox.run_many("c", "s", [""], LIMITS)
    assert run.status == "ok"
    assert run.stdout == "42"
    fields = [c.request.url.params["fields"] for c in get.calls]
    assert fields[:3] == ["token,status"] * 3
    assert len(fields) == 4
    assert "stdout" in fields[3]


@pytest.mark.anyio
@respx.mock
async def test_queue_time_not_counted_in_poll_timeout() -> None:
    mock_polls(sequence(*[1] * 8, 3), done(3, "ok"))
    sandbox = Judge0Sandbox(URL, poll_timeout_s=0.02, poll_interval_s=0.005)
    [run] = await sandbox.run_many("c", "s", [""], LIMITS)
    assert run.status == "ok"


@pytest.mark.anyio
@respx.mock
async def test_batch_ceiling_covers_queue_time() -> None:
    mock_polls(sequence(1), done(3))
    sandbox = Judge0Sandbox(
        URL, poll_timeout_s=10, poll_interval_s=0.005, batch_timeout_s=0.02
    )
    [run] = await sandbox.run_many("c", "s", [""], LIMITS)
    assert run.status == "internal"
    assert "timeout" in run.stderr


def test_get_sandbox_judge0() -> None:
    settings = Settings(judge0_url=URL, judge0_auth_token="tok")
    sandbox = get_sandbox(settings)
    assert isinstance(sandbox, Judge0Sandbox)
    assert sandbox.name == "judge0"
    assert sandbox.languages() == [
        "c",
        "cpp17",
        "cpp20",
        "python312",
        "go",
        "rust",
        "java",
    ]


@pytest.mark.parametrize("lang", ["cpp23", "python313"])
@pytest.mark.anyio
@respx.mock
async def test_variant_without_judge0_id_is_internal_without_request(
    lang: str,
) -> None:
    runs = await Judge0Sandbox(URL).run_many(lang, "s", ["", ""], LIMITS)
    assert [r.status for r in runs] == ["internal", "internal"]
    assert "not in Judge0" in runs[0].stderr
    assert not respx.calls


@pytest.mark.anyio
@respx.mock
async def test_versions_from_judge0() -> None:
    route = respx.get(f"{URL}/languages").mock(
        return_value=httpx.Response(
            200,
            json=[
                {"id": 71, "name": "Python (3.8.1)"},
                {"id": 54, "name": "C++ (GCC 9.2.0)"},
                {"id": 999, "name": "Brainfuck (1.0)"},
                {"id": 62},
                "junk",
            ],
        )
    )
    versions = await Judge0Sandbox(URL, auth_token="tok").versions()
    assert versions == {
        "cpp17": "C++ 17 (GCC 9.2.0)",
        "cpp20": "C++ 20 (GCC 9.2.0)",
        # Judge0 runs Python 3.12 tasks on its 3.8.1, and the name says so
        "python312": "Python 3.12 (3.8.1)",
    }
    assert route.calls.last.request.headers["X-Auth-Token"] == "tok"


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(503),
        httpx.Response(200, text="<html>"),
        httpx.ConnectError("refused"),
    ],
)
@pytest.mark.anyio
@respx.mock
async def test_versions_error_is_empty(reply: httpx.Response | Exception) -> None:
    route = respx.get(f"{URL}/languages")
    if isinstance(reply, Exception):
        route.mock(side_effect=reply)
    else:
        route.mock(return_value=reply)
    assert await Judge0Sandbox(URL).versions() == {}
