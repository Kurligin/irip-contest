from collections import Counter
from types import SimpleNamespace
from typing import Any

import httpx
import openai
import pytest

from app.judging.testgen import (
    ReferenceGenerationError,
    fill_expected,
    generate_ai_solutions,
    generate_reference,
    generate_test_inputs,
)
from app.llm import LLMUnavailable, OpenAIClient
from app.models import Task, TestCase
from app.sandbox.base import Limits, RunResult, SandboxUnavailable
from app.sandbox.judge0 import MAX_CPU_S


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class FakeLLM:
    def __init__(
        self, json_answers: tuple[dict, ...] = (), code_answers: tuple[str, ...] = ()
    ) -> None:
        self.json_answers = list(json_answers)
        self.code_answers = list(code_answers)
        self.prompts: list[str] = []

    async def complete_json(self, system: str, user: str, schema: dict) -> dict:
        self.prompts.append(user)
        return self.json_answers.pop(0)

    async def complete_code(self, system: str, user: str, lang: str) -> str:
        self.prompts.append(user)
        return self.code_answers.pop(0) if self.code_answers else f"{lang} code"


class FakeSandbox:
    """Runs a "program" given as a dict: stdin -> RunResult."""

    name = "fake"

    def __init__(self, programs: dict[str, dict[str, RunResult]]) -> None:
        self.programs = programs
        self.calls: list[tuple[str, str, list[str], Limits]] = []

    def languages(self) -> list[str]:
        return ["python", "cpp"]

    async def run_many(
        self, lang: str, source: str, stdins: list[str], limits: Limits
    ) -> list[RunResult]:
        self.calls.append((lang, source, stdins, limits))
        return [self.programs[source][s] for s in stdins]


def ok(stdout: str) -> RunResult:
    return RunResult("ok", stdout, "", "", 10, 1000, 20)


def tle() -> RunResult:
    return RunResult("tle", "", "", "", 1000, 1000, 1100)


def make_task(**kw: Any) -> Task:
    return Task(
        id=7,
        position=1,
        title="Сумма",
        statement_md="Выведите сумму двух чисел.",
        examples=[{"input": "1 2\n", "output": "3\n"}],
        time_limit_ms=1500,
        memory_mb=128,
        max_score=10,
        **kw,
    )


def items(*kinds: str, **extra: str) -> dict:
    return {
        "tests": [
            {"label": f"{k} {i}", "kind": k, "input": f"{i} {i}\n", **extra}
            for i, k in enumerate(kinds)
        ]
    }


FULL = ("killer", "easy", "medium", "medium", "medium", "edge", "edge")


@pytest.mark.anyio
async def test_inputs_have_required_kinds() -> None:
    no_edge = items("killer", "easy", "medium", "medium", "medium")
    llm = FakeLLM(json_answers=(no_edge, items(*FULL)))

    tests = await generate_test_inputs(llm, make_task())

    assert len(llm.prompts) == 2
    kinds = Counter(t["kind"] for t in tests)
    assert kinds["killer"] == 1 and kinds["easy"] == 1
    assert kinds["medium"] >= 3 and kinds["edge"] >= 2
    assert "Выведите сумму двух чисел." in llm.prompts[0]


@pytest.mark.anyio
async def test_reference_retries_until_examples_pass() -> None:
    llm = FakeLLM(code_answers=("v1", "v2"))
    sandbox = FakeSandbox({"v1": {"1 2\n": ok("4\n")}, "v2": {"1 2\n": ok("3\n")}})
    task = make_task()

    assert await generate_reference(llm, sandbox, task) == "v2"
    assert sandbox.calls[0][3] == Limits(1500, 128)


@pytest.mark.anyio
async def test_reference_gives_up() -> None:
    llm = FakeLLM(code_answers=("v1", "v2", "v3"))
    sandbox = FakeSandbox(
        {
            "v1": {"1 2\n": ok("4\n")},
            "v2": {"1 2\n": tle()},
            "v3": {"1 2\n": ok("12\n")},
        }
    )

    with pytest.raises(ReferenceGenerationError, match="12"):
        await generate_reference(llm, sandbox, make_task(), attempts=3)
    assert len(sandbox.calls) == 3


@pytest.mark.anyio
async def test_expected_from_reference_not_from_llm() -> None:
    llm = FakeLLM(json_answers=(items(*FULL, expected="999"),))
    task = make_task(reference_lang="python", reference_source="ref")

    inputs = await generate_test_inputs(llm, task)
    tests = [TestCase(position=i, **t) for i, t in enumerate(inputs)]
    sandbox = FakeSandbox({"ref": {t.input: ok(f"out {t.input}") for t in tests}})
    filled = await fill_expected(sandbox, task, tests)

    assert all("expected" not in t for t in inputs)
    assert [t.expected for t in filled] == [f"out {t.input}" for t in tests]
    assert all(t.valid for t in filled)


@pytest.mark.anyio
async def test_invalid_when_reference_fails() -> None:
    task = make_task(reference_lang="python", reference_source="ref")
    tests = [
        TestCase(position=0, kind="easy", input="1 1\n"),
        TestCase(position=1, kind="killer", input="big\n"),
    ]
    sandbox = FakeSandbox({"ref": {"1 1\n": ok("2\n"), "big\n": tle()}})

    filled = await fill_expected(sandbox, task, tests)

    assert [t.valid for t in filled] == [True, False]
    assert filled[0].expected == "2\n"
    assert [t.invalid_reason for t in filled] == ["", "эталон: TLE"]


@pytest.mark.anyio
async def test_fill_expected_raises_when_sandbox_is_down() -> None:
    task = make_task(reference_lang="python", reference_source="ref")
    tests = [TestCase(position=0, kind="easy", input="1 1\n", expected="2\n")]
    down = RunResult("internal", "", "", "", None, None, 0)
    sandbox = FakeSandbox({"ref": {"1 1\n": down}})

    with pytest.raises(SandboxUnavailable):
        await fill_expected(sandbox, task, tests)
    assert tests[0].expected == "2\n" and tests[0].valid is not False


@pytest.mark.anyio
async def test_reference_gets_three_times_the_time_limit() -> None:
    task = make_task(reference_lang="python", reference_source="ref")
    sandbox = FakeSandbox({"ref": {"1 1\n": ok("2\n")}})
    await fill_expected(
        sandbox, task, [TestCase(position=0, kind="easy", input="1 1\n")]
    )
    task.time_limit_ms = 10_000
    await fill_expected(
        sandbox, task, [TestCase(position=0, kind="easy", input="1 1\n")]
    )
    assert [c[3].time_ms for c in sandbox.calls] == [4500, MAX_CPU_S * 1000]


@pytest.mark.anyio
async def test_inputs_keep_the_best_attempt() -> None:
    llm = FakeLLM(json_answers=(items(*FULL[:-1]), items("easy"), items("edge")))

    tests = await generate_test_inputs(llm, make_task())

    assert len(tests) == len(FULL) - 1


@pytest.mark.anyio
async def test_ai_solutions_per_language() -> None:
    llm = FakeLLM()

    sols = await generate_ai_solutions(llm, make_task(), per_lang=2)

    assert sorted(s.lang for s in sols) == ["cpp", "cpp", "python", "python"]
    assert all(s.task_id == 7 and s.source for s in sols)


@pytest.mark.anyio
async def test_openai_client_strips_code_fence() -> None:
    client = OpenAIClient("http://llm.test/v1", "key", "m")
    sent: dict[str, Any] = {}

    async def create(**kw: Any) -> SimpleNamespace:
        sent.update(kw)
        content = "Вот код:\n```python\nprint(1)\n```\n"
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )

    client._client.chat.completions.create = create  # type: ignore[method-assign]

    assert await client.complete_code("s", "u", "python") == "print(1)\n"
    assert sent["model"] == "m"


def _client_answering(content: str) -> OpenAIClient:
    client = OpenAIClient("http://llm.test/v1", "key", "m")

    async def create(**kw: Any) -> SimpleNamespace:
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )

    client._client.chat.completions.create = create  # type: ignore[method-assign]
    return client


@pytest.mark.anyio
async def test_openai_client_reads_fenced_json() -> None:
    client = _client_answering('```json\n{"tests": []}\n```')
    assert await client.complete_json("s", "u", {}) == {"tests": []}


@pytest.mark.anyio
async def test_openai_errors_become_llm_unavailable() -> None:
    client = OpenAIClient("http://llm.test/v1", "key", "m")

    async def create(**kw: Any) -> SimpleNamespace:
        raise openai.APIConnectionError(request=httpx.Request("POST", "http://x"))

    client._client.chat.completions.create = create  # type: ignore[method-assign]
    with pytest.raises(LLMUnavailable):
        await client.complete_code("s", "u", "python")


@pytest.mark.anyio
async def test_reference_with_sandbox_down_is_unavailable_at_once() -> None:
    llm = FakeLLM(code_answers=("ref", "ref", "ref"))
    down = RunResult("internal", "", "judge0 down", "", None, None, 0)
    sandbox = FakeSandbox({"ref": {"1 2\n": down}})

    with pytest.raises(SandboxUnavailable):
        await generate_reference(llm, sandbox, make_task())
    assert len(llm.prompts) == 1  # no more paid calls to the model


@pytest.mark.anyio
async def test_example_keeps_its_answer_and_is_checked_by_reference() -> None:
    task = make_task(reference_lang="python", reference_source="ref")
    tests = [
        TestCase(position=0, kind="example", input="1 2\n", expected="3\n"),
        TestCase(position=1, kind="example", input="2 2\n", expected="5\n"),
    ]
    sandbox = FakeSandbox({"ref": {"1 2\n": ok("3"), "2 2\n": ok("4\n")}})

    filled = await fill_expected(sandbox, task, tests)

    assert [t.expected for t in filled] == ["3\n", "5\n"]
    assert [t.valid for t in filled] == [True, False]
    assert filled[1].invalid_reason == "эталон не совпал с ответом из условия"
