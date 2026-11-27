"""Tests, reference solution and AI baseline solutions from the task statement.

Only the statement, examples, limits and language go to the model: no student
names and no student code. Expected outputs never come from the model, only
from running the reference in the sandbox.
"""

import asyncio
from collections import Counter
from typing import Any

from app.judging.compare import outputs_match
from app.llm import LLMClient
from app.models import LANGS, AiSolution, Task, TestCase
from app.sandbox.base import Limits, RunResult, Sandbox, SandboxUnavailable
from app.sandbox.judge0 import MAX_CPU_S

GEN_KINDS = ("killer", "easy", "medium", "edge")
# minimum count of each kind in a generated set
REQUIRED = {"killer": 1, "easy": 1, "medium": 3, "edge": 2}
LANG_NAMES = {"python": "Python 3", "cpp": "C++17"}

TESTS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "tests": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "label": {"type": "string"},
                    "kind": {"enum": list(GEN_KINDS)},
                    "input": {"type": "string"},
                },
                "required": ["label", "kind", "input"],
            },
        }
    },
    "required": ["tests"],
}

TESTS_SYSTEM = (
    "Ты составляешь тесты к задаче олимпиадного программирования. "
    "Нужны только входные данные, ответы не пиши. Набор: ровно 1 тест kind=killer "
    "(максимальный размер по ограничениям условия, проверка эффективности), "
    "1 тест kind=easy, 3–4 теста kind=medium, не меньше 2 тестов kind=edge "
    "(граничные случаи по смыслу условия: пустой ввод, ноль, один элемент и т. п.). "
    "label — короткое описание теста по-русски. input — ввод ровно в формате условия."
)
CODE_SYSTEM = (
    "Ты решаешь задачу олимпиадного программирования. Программа читает stdin и "
    "пишет stdout строго в формате условия, без лишнего вывода. "
    "Ответь только кодом в одном блоке."
)


class ReferenceGenerationError(Exception):
    """The model could not produce a reference that passes the examples."""


def _task_prompt(task: Task, lang: str | None = None) -> str:
    parts = [f"# {task.title}", task.statement_md]
    for i, ex in enumerate(task.examples, 1):
        parts.append(f"Пример {i}. Ввод:\n{ex['input']}\nВывод:\n{ex['output']}")
    parts.append(
        f"Ограничения: время {task.time_limit_ms} мс, память {task.memory_mb} МБ."
    )
    if lang:
        parts.append(f"Язык: {LANG_NAMES.get(lang, lang)}.")
    return "\n\n".join(parts)


def _missing(tests: list[dict[str, str]]) -> dict[str, int]:
    have = Counter(t["kind"] for t in tests)
    return {k: n - have[k] for k, n in REQUIRED.items() if have[k] < n}


async def generate_test_inputs(
    llm: LLMClient, task: Task, attempts: int = 3
) -> list[dict[str, str]]:
    """Items {label, kind, input}; asks again while a required kind is short.

    After `attempts` the most complete set is returned: the teacher adds the rest.
    """
    prompt = _task_prompt(task)
    best: list[dict[str, str]] = []
    for _ in range(attempts):
        try:
            answer = await llm.complete_json(TESTS_SYSTEM, prompt, TESTS_SCHEMA)
        except ValueError:  # not JSON: one more try
            continue
        raw = answer.get("tests")
        # whitelist the fields: an "expected" from the model is dropped here
        tests = [
            {"label": str(t.get("label", "")), "kind": t["kind"], "input": t["input"]}
            for t in (raw if isinstance(raw, list) else [])
            if isinstance(t, dict)
            and t.get("kind") in GEN_KINDS
            and isinstance(t.get("input"), str)
        ]
        missing = _missing(tests)
        if sum(missing.values()) < sum(_missing(best).values()):
            best = tests
        if not missing:
            break
        short = ", ".join(f"{k}: ещё {n}" for k, n in missing.items())
        prompt = (
            f"{_task_prompt(task)}\n\nВ прошлом наборе не хватило тестов ({short})."
        )
    return best


def _limits(task: Task) -> Limits:
    return Limits(task.time_limit_ms, task.memory_mb)


def _failure(result: RunResult, expected: str) -> str | None:
    if result.status != "ok":
        detail = (result.compile_output or result.stderr)[:500]
        return f"{result.status}: {detail}" if detail else result.status
    if not outputs_match(expected, result.stdout):
        return f"ожидалось {expected[:200]!r}, получено {result.stdout[:200]!r}"
    return None


async def generate_reference(
    llm: LLMClient,
    sandbox: Sandbox,
    task: Task,
    lang: str = "python",
    attempts: int = 3,
) -> str:
    """Reference source that passes every example of the statement."""
    prompt = _task_prompt(task, lang)
    stdins = [ex["input"] for ex in task.examples]
    error = ""
    for _ in range(attempts):
        source = await llm.complete_code(CODE_SYSTEM, prompt, lang)
        results = await sandbox.run_many(lang, source, stdins, _limits(task))
        if any(r.status == "internal" for r in results):
            # not the model's fault: asking it again only costs tokens
            raise SandboxUnavailable("песочница недоступна, повторите позже")
        failures = [
            f"пример {i}: {f}"
            for i, (ex, r) in enumerate(zip(task.examples, results, strict=True), 1)
            if (f := _failure(r, ex["output"]))
        ]
        if not failures:
            return source
        error = "; ".join(failures)
        prompt = (
            f"{_task_prompt(task, lang)}\n\nПрошлое решение:\n{source}\n"
            f"Оно не прошло примеры: {error}"
        )
    raise ReferenceGenerationError(f"эталон не прошёл примеры: {error}")


async def fill_expected(
    sandbox: Sandbox, task: Task, tests: list[TestCase]
) -> list[TestCase]:
    """expected = output of the reference; a test it fails on becomes invalid.

    An example keeps the answer from the statement and is invalid when the
    reference prints something else."""
    if not task.reference_source or not task.reference_lang:
        raise ReferenceGenerationError("у задачи нет эталона")
    # the reference may be slower than the solutions the limit is set for
    # (Python against a C++ limit): give it 3x, within the sandbox maximum
    limits = Limits(min(task.time_limit_ms * 3, MAX_CPU_S * 1000), task.memory_mb)
    results = await sandbox.run_many(
        task.reference_lang,
        task.reference_source,
        [t.input for t in tests],
        limits,
    )
    if any(r.status == "internal" for r in results):
        raise SandboxUnavailable("песочница недоступна, повторите позже")
    for test, result in zip(tests, results, strict=True):
        test.valid = result.status == "ok"
        reason = "" if test.valid else f"эталон: {result.status.upper()}"
        if test.kind == "example":
            if test.valid and not outputs_match(test.expected, result.stdout):
                test.valid = False
                reason = "эталон не совпал с ответом из условия"
        else:
            test.expected = result.stdout if test.valid else ""
        test.invalid_reason = reason
    return tests


async def generate_ai_solutions(
    llm: LLMClient, task: Task, per_lang: int = 3
) -> list[AiSolution]:
    """Unsaved AI solutions from the statement only; the caller stores them."""

    async def one(lang: str) -> AiSolution:
        source = await llm.complete_code(CODE_SYSTEM, _task_prompt(task, lang), lang)
        return AiSolution(task_id=task.id, lang=lang, source=source)

    return list(
        await asyncio.gather(*(one(lang) for lang in LANGS for _ in range(per_lang)))
    )
