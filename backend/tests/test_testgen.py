from collections import Counter
from types import SimpleNamespace
from typing import Any

import httpx
import openai
import pytest

from app.judging.testgen import (
    REFERENCE_OUTPUT_MAX,
    ReferenceGenerationError,
    check_answers,
    fill_expected,
    generate_ai_solutions,
    generate_reference,
    generate_test_inputs,
    refill_and_check,
)
from app.llm import LLMUnavailable, OpenAIClient
from app.models import Task, TestCase
from app.sandbox.base import MAX_FILE_KB, Limits, RunResult, SandboxUnavailable
from app.sandbox.jobe import MAX_TIME_MS
from app.sandbox.langs import VARIANTS

GEN = "killer generator"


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
    """Runs a "program" given as a dict: stdin -> RunResult.

    GEN, the killer generator of `items`, prints "0 0\n" unless overridden."""

    name = "fake"
    max_memory_mb = 500
    max_time_ms = MAX_TIME_MS

    def __init__(self, programs: dict[str, dict[str, RunResult]]) -> None:
        self.programs = {GEN: {"": ok("0 0\n")}, **programs}
        self.calls: list[tuple[str, str, list[str], Limits]] = []
        self.runs = list(VARIANTS)

    def languages(self) -> list[str]:
        return self.runs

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
    """A killer comes as a generator (GEN), the rest as literal inputs."""
    return {
        "tests": [
            {
                "label": f"{k} {i}",
                "kind": k,
                **({"generator": GEN} if k == "killer" else {"input": f"{i} {i}\n"}),
                **extra,
            }
            for i, k in enumerate(kinds)
        ]
    }


FULL = ("killer", "easy", "medium", "medium", "medium", "edge", "edge")


@pytest.mark.anyio
async def test_inputs_have_required_kinds() -> None:
    no_edge = items("killer", "easy", "medium", "medium", "medium")
    llm = FakeLLM(json_answers=(no_edge, items(*FULL)))

    tests = await generate_test_inputs(llm, FakeSandbox({}), make_task())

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
async def test_reference_runs_as_task_variant() -> None:
    """A C++ draft is checked as the task's C++ variant, as fill_expected runs it."""
    sandbox = FakeSandbox({"cpp code": {"1 2\n": ok("3\n")}})
    task = make_task(languages=["python", "cpp20"])

    assert await generate_reference(FakeLLM(), sandbox, task, "cpp") == "cpp code"
    assert [c[0] for c in sandbox.calls] == ["cpp20"]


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

    with pytest.raises(
        ReferenceGenerationError, match="не проходит примеры: 1\\. Попробуйте"
    ):
        await generate_reference(llm, sandbox, make_task(), attempts=3)
    assert len(sandbox.calls) == 3


@pytest.mark.anyio
async def test_expected_from_reference_not_from_llm() -> None:
    llm = FakeLLM(json_answers=(items(*FULL, expected="999"),))
    task = make_task(reference_lang="python", reference_source="ref")

    inputs = await generate_test_inputs(llm, FakeSandbox({}), task)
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


def custom(stdin: str, expected: str) -> TestCase:
    return TestCase(position=0, kind="custom", input=stdin, expected=expected)


@pytest.mark.anyio
async def test_check_keeps_a_matching_answer() -> None:
    task = make_task(reference_lang="python", reference_source="ref")
    sandbox = FakeSandbox({"ref": {"1 2\n": ok("3\n"), "2 2\n": ok("4\n")}})
    test = custom("2 2\n", "4")

    await check_answers(sandbox, task, [test])

    assert (test.expected, test.valid, test.invalid_reason) == ("4", True, "")
    assert test.reference_output is None and test.ref_checked


@pytest.mark.anyio
async def test_check_flags_a_wrong_answer_and_keeps_it() -> None:
    task = make_task(reference_lang="python", reference_source="ref")
    sandbox = FakeSandbox({"ref": {"1 2\n": ok("3\n"), "2 2\n": ok("4\n")}})
    test = custom("2 2\n", "5")

    await check_answers(sandbox, task, [test])

    assert test.expected == "5" and test.valid is False
    assert test.invalid_reason == "ответ не совпадает с эталоном"
    assert test.reference_output == "4\n" and test.ref_checked


@pytest.mark.anyio
async def test_check_reference_out_of_limits() -> None:
    task = make_task(reference_lang="python", reference_source="ref")
    sandbox = FakeSandbox({"ref": {"1 2\n": ok("3\n"), "9 9\n": tle()}})
    test = custom("9 9\n", "18")

    await check_answers(sandbox, task, [test])

    assert test.valid is False and test.invalid_reason == "эталон: TLE"
    assert test.expected == "18" and test.reference_output is None


@pytest.mark.anyio
async def test_check_raises_when_sandbox_is_down() -> None:
    task = make_task(reference_lang="python", reference_source="ref")
    down = RunResult("internal", "", "", "", None, None, 0)
    sandbox = FakeSandbox({"ref": {"1 2\n": ok("3\n"), "2 2\n": down}})
    test = custom("2 2\n", "5")

    with pytest.raises(SandboxUnavailable):
        await check_answers(sandbox, task, [test])
    assert test.valid is not False and test.reference_output is None


@pytest.mark.anyio
async def test_check_hints_at_input_format() -> None:
    """The reference fails on the test but passes the examples: the input, not the
    reference, is likely wrong. Whether the examples pass is known without a run."""
    task = make_task(reference_lang="python", reference_source="ref")
    crash = RunResult("re", "", "ValueError", "", 10, 1000, 20)
    sandbox = FakeSandbox({"ref": {"1,2\n": crash}})
    test = custom("1,2\n", "3")

    await check_answers(sandbox, task, [test], examples_pass=True)

    assert test.invalid_reason == "эталон: RE — вход, вероятно, не по формату условия"
    assert [c[2] for c in sandbox.calls] == [["1,2\n"]]  # the examples do not run


@pytest.mark.anyio
async def test_check_no_format_hint_when_examples_fail_too() -> None:
    task = make_task(reference_lang="python", reference_source="ref")
    crash = RunResult("re", "", "ValueError", "", 10, 1000, 20)
    sandbox = FakeSandbox({"ref": {"1,2\n": crash}})
    test = custom("1,2\n", "3")

    await check_answers(sandbox, task, [test], examples_pass=False)

    assert test.invalid_reason == "эталон: RE"


@pytest.mark.anyio
async def test_refill_and_check_in_one_batch() -> None:
    """Saving a reference: generated tests and examples get its answers, custom tests
    are checked against it, all in one run; the hint follows the refilled examples."""
    task = make_task(reference_lang="python", reference_source="ref")
    crash = RunResult("re", "", "ValueError", "", 10, 1000, 20)
    sandbox = FakeSandbox(
        {"ref": {"1 2\n": ok("3\n"), "5 5\n": ok("10\n"), "1,2\n": crash}}
    )
    example = TestCase(position=1, kind="example", input="1 2\n", expected="3\n")
    gen = TestCase(position=2, kind="easy", input="5 5\n", expected="9\n")
    gen.reference_output = "stale\n"
    own = custom("1,2\n", "3")

    await refill_and_check(sandbox, task, [example, gen], [own])

    assert [c[2] for c in sandbox.calls] == [["1 2\n", "5 5\n", "1,2\n"]]
    assert (gen.expected, gen.valid, gen.reference_output) == ("10\n", True, None)
    assert example.valid and own.expected == "3"
    assert own.invalid_reason == "эталон: RE — вход, вероятно, не по формату условия"


@pytest.mark.anyio
async def test_check_cuts_a_long_reference_answer() -> None:
    task = make_task(reference_lang="python", reference_source="ref")
    long = "7" * (REFERENCE_OUTPUT_MAX + 10)
    sandbox = FakeSandbox({"ref": {"1 2\n": ok("3\n"), "big\n": ok(long)}})
    test = custom("big\n", "8")

    await check_answers(sandbox, task, [test])

    assert test.reference_output == long[:REFERENCE_OUTPUT_MAX]


@pytest.mark.anyio
async def test_check_runs_like_fill_expected() -> None:
    """Same variant and limits as the expected of generated tests: one batch."""
    task = make_task(
        reference_lang="cpp", reference_source="ref", languages=["python", "cpp20"]
    )
    sandbox = FakeSandbox({"ref": {"1 2\n": ok("3\n"), "2 2\n": ok("4\n")}})

    await check_answers(sandbox, task, [custom("2 2\n", "4")])

    [(lang, _, stdins, limits)] = sandbox.calls
    assert lang == "cpp20" and limits == Limits(4500, 128)
    assert stdins == ["2 2\n"]  # the examples are not run again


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
    assert [c[3].time_ms for c in sandbox.calls] == [4500, MAX_TIME_MS]


@pytest.mark.anyio
async def test_inputs_keep_the_best_attempt() -> None:
    llm = FakeLLM(json_answers=(items(*FULL[:-1]), items("easy"), items("edge")))

    tests = await generate_test_inputs(llm, FakeSandbox({}), make_task())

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
    down = RunResult("internal", "", "sandbox down", "", None, None, 0)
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


BIG = "100000\n" + " ".join(["7"] * 100_000) + "\n"


@pytest.mark.anyio
async def test_killer_from_generator() -> None:
    llm = FakeLLM(json_answers=(items(*FULL),))
    sandbox = FakeSandbox({GEN: {"": ok(BIG)}})

    tests = await generate_test_inputs(llm, sandbox, make_task())

    killer = [t for t in tests if t["kind"] == "killer"]
    assert killer == [{"label": "killer 0", "kind": "killer", "input": BIG}]
    assert sandbox.calls == [("python", GEN, [""], Limits(5000, 256, MAX_FILE_KB - 1))]
    assert len(llm.prompts) == 1


@pytest.mark.anyio
@pytest.mark.parametrize(
    "bad",
    [
        RunResult("re", "", "Traceback", "", 10, 1000, 20),
        ok(""),
        ok("5\n1 2\n"),  # fewer numbers than n
    ],
)
async def test_killer_generator_fails_then_retry(bad: RunResult) -> None:
    first = items(*FULL)
    first["tests"][0]["generator"] = "bad"
    llm = FakeLLM(json_answers=(first, items(*FULL)))
    sandbox = FakeSandbox({"bad": {"": bad}})

    tests = await generate_test_inputs(llm, sandbox, make_task())

    assert len(llm.prompts) == 2 and "killer: ещё 1" in llm.prompts[1]
    assert [t["input"] for t in tests if t["kind"] == "killer"] == ["0 0\n"]


@pytest.mark.anyio
async def test_killer_without_generator_is_dropped() -> None:
    answer = items(*FULL)
    answer["tests"][0] = {"label": "k", "kind": "killer", "input": "1 1\n"}
    llm = FakeLLM(json_answers=(answer,) * 3)

    tests = await generate_test_inputs(llm, FakeSandbox({}), make_task())

    assert len(llm.prompts) == 3
    assert not [t for t in tests if t["kind"] == "killer"]


@pytest.mark.anyio
async def test_killer_generator_with_sandbox_down_raises() -> None:
    down = RunResult("internal", "", "", "", None, None, 0)
    llm = FakeLLM(json_answers=(items(*FULL),))

    with pytest.raises(SandboxUnavailable):
        await generate_test_inputs(llm, FakeSandbox({GEN: {"": down}}), make_task())


@pytest.mark.anyio
async def test_inconsistent_n_dropped() -> None:
    answer = items(*FULL)
    extra = ["5\n1 2\n", "3\n1 2 3\n", "5\n", "2\nab\n", "0\n\n"]
    answer["tests"] += [{"label": s, "kind": "medium", "input": s} for s in extra]
    llm = FakeLLM(json_answers=(answer,))

    tests = await generate_test_inputs(llm, FakeSandbox({}), make_task())

    inputs = [t["input"] for t in tests]
    assert "5\n1 2\n" not in inputs
    # n numbers, a lone n, non-numeric data: not this check's business
    assert all(s in inputs for s in extra[1:])
    assert len(llm.prompts) == 1


@pytest.mark.anyio
async def test_duplicates_of_examples_and_each_other_dropped() -> None:
    answer = items(*FULL)
    dups = ["1  2\n", "7 7\n", " 7 7 "]  # example "1 2\n" up to spaces; "7 7" twice
    answer["tests"] += [{"label": s, "kind": "medium", "input": s} for s in dups]
    llm = FakeLLM(json_answers=(answer,))

    tests = await generate_test_inputs(llm, FakeSandbox({}), make_task())

    keys = [" ".join(t["input"].split()) for t in tests]
    assert "1 2" not in keys
    assert keys.count("7 7") == 1
    assert len(keys) == len(FULL) + 1
