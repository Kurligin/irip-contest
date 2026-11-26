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
    assert "X-Auth-Token" not in request.headers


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


def test_get_sandbox_judge0() -> None:
    settings = Settings(judge0_url=URL, judge0_auth_token="tok")
    sandbox = get_sandbox(settings)
    assert isinstance(sandbox, Judge0Sandbox)
    assert sandbox.name == "judge0"
    assert set(sandbox.languages()) == {"c", "cpp", "python", "go", "rust", "java"}
