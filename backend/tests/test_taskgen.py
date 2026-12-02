import asyncio
from typing import Any

import pytest

from app.judging.taskgen import DraftError, reference_lang, write_draft
from app.llm import LLMUnavailable
from app.models import Task
from app.sandbox.base import RunResult, SandboxUnavailable
from tests.test_testgen import FULL, FakeLLM, FakeSandbox, items, ok

# inputs of items(*FULL): the killer prints "0 0\n", the rest are "i i\n"
INPUTS = ["0 0\n", *(f"{i} {i}\n" for i in range(1, 7))]


def sums(**override: RunResult) -> dict[str, RunResult]:
    """A program that adds two numbers, on the example and every generated input."""
    out = {s: ok(f"{sum(map(int, s.split()))}\n") for s in ["1 2\n", *INPUTS]}
    return out | override


def draft(**kw: Any) -> dict[str, Any]:
    return {
        "title": "Сумма",
        "statement_md": "Выведите сумму.\n\n## Формат ввода\nДва числа.",
        "examples": [{"input": "1 2\n", "output": "3\n"}],
        "reference": "REF",
        **kw,
    }


def base() -> Task:
    return Task(
        practice_id=1,
        position=0,
        title="",
        examples=[],
        languages=["python", "cpp"],
        time_limit_ms=1000,
        memory_mb=256,
        max_score=10.0,
    )


def run(
    llm: FakeLLM,
    sandbox: FakeSandbox,
    difficulty: str = "medium",
    done: list[str] | None = None,
) -> tuple[Any, list[str]]:
    stages: list[str] = []
    result = asyncio.run(
        write_draft(
            llm,
            sandbox,
            base(),
            "реализовать сумму двух чисел",
            [("Лекция 1", "Сложение целых чисел")],
            difficulty,  # type: ignore[arg-type]
            done or [],
            stages.append,
        )
    )
    return result, stages


def test_draft_with_reference_tests_and_cross_check() -> None:
    llm = FakeLLM(json_answers=(draft(), items(*FULL)), code_answers=("SECOND",))
    sandbox = FakeSandbox({"REF": sums(), "SECOND": sums()})

    result, stages = run(llm, sandbox, "hard", done=["Произведение"])

    task = result.task
    assert task.title == "Сумма" and task.draft and task.starred
    assert (task.reference_lang, task.reference_source) == ("python", "REF")
    assert result.notes == []
    assert [t.kind for t in result.tests] == ["example", *FULL]
    assert [t.position for t in result.tests] == list(range(1, 9))
    assert all(t.valid for t in result.tests)
    assert result.tests[2].expected == "2\n"  # "1 1" by the reference
    assert result.second is not None and result.second.source == "SECOND"
    assert stages == ["Проверяю эталон", "Составляю тесты", "Сверяю второе решение"]
    # the teacher's hint is the main part, the materials and done tasks are there
    prompt = llm.prompts[0]
    assert prompt.startswith("Наводка преподавателя (главное):\nреализовать сумму")
    assert "### Лекция 1\nСложение целых чисел" in prompt
    assert "Уже составлены задачи: Произведение" in prompt
    assert "сложная" in prompt


def test_reference_fixed_once_with_the_error() -> None:
    llm = FakeLLM(json_answers=(draft(), items(*FULL)), code_answers=("REF2", "SECOND"))
    sandbox = FakeSandbox(
        {"REF": {"1 2\n": ok("4\n")}, "REF2": sums(), "SECOND": sums()}
    )

    result, _ = run(llm, sandbox)

    assert result.task.reference_source == "REF2" and result.notes == []
    assert "Оно не прошло примеры: пример 1: ожидалось" in llm.prompts[1]


def test_reference_failing_twice_leaves_a_note_and_no_tests() -> None:
    llm = FakeLLM(json_answers=(draft(),), code_answers=("REF2",))
    bad = {"1 2\n": ok("4\n")}
    sandbox = FakeSandbox({"REF": bad, "REF2": bad})

    result, stages = run(llm, sandbox)

    assert result.task.draft and result.task.reference_source is None
    assert result.tests == [] and result.second is None
    assert result.notes[0].startswith("эталон не прошёл примеры: пример 1")
    assert stages == ["Проверяю эталон"]


def test_solutions_differ_on_tests() -> None:
    wrong = sums(**{"3 3\n": ok("7\n"), "4 4\n": ok("9\n")})
    llm = FakeLLM(json_answers=(draft(), items(*FULL)), code_answers=("SECOND",))
    sandbox = FakeSandbox({"REF": sums(), "SECOND": wrong})

    result, _ = run(llm, sandbox)

    # tests: 1 example, 2 killer "0 0", 3 "1 1", ..., 5 "3 3", 6 "4 4"
    assert result.notes == ["решения расходятся на тестах 5, 6"]


def test_incomplete_draft_is_a_draft_error() -> None:
    llm = FakeLLM(json_answers=(draft(examples=[]),))
    with pytest.raises(DraftError):
        run(llm, FakeSandbox({}))


class DownLLM(FakeLLM):
    async def complete_json(self, system: str, user: str, schema: dict) -> dict:
        raise LLMUnavailable("503")


def test_model_unavailable_passes_through() -> None:
    with pytest.raises(LLMUnavailable):
        run(DownLLM(), FakeSandbox({}))


def test_sandbox_outage_passes_through() -> None:
    internal = RunResult("internal", "", "", "", 0, 0, 0)
    llm = FakeLLM(json_answers=(draft(),))
    with pytest.raises(SandboxUnavailable):
        run(llm, FakeSandbox({"REF": {"1 2\n": internal}}))


def test_reference_lang_follows_the_practice() -> None:
    assert reference_lang(["python", "cpp"]) == "python"
    assert reference_lang(["cpp20"]) == "cpp"
    assert reference_lang(["java"]) == "python"
