"""Tests, reference solution and AI baseline solutions from the task statement.

Only the statement, examples, limits and language go to the model: no student
names and no student code. Expected outputs never come from the model, only
from running the reference in the sandbox.
"""

import asyncio
import logging
import re
from collections import Counter
from typing import Any

from app.judging.compare import outputs_match
from app.llm import LLMClient
from app.models import LANGS, AiSolution, Task, TestCase
from app.sandbox.base import (
    MAX_FILE_KB,
    Limits,
    RunResult,
    Sandbox,
    SandboxUnavailable,
)
from app.sandbox.langs import pick

log = logging.getLogger("app.judging.testgen")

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
                    "generator": {"type": "string"},
                },
                "required": ["label", "kind"],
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
    "label — короткое описание теста по-русски. Для easy, medium и edge поле input — "
    "ввод ровно в формате условия. Для killer вместо input дай поле generator: "
    "короткую программу на Python 3.12, "
    "которая печатает в stdout ввод максимального размера по условию; случайные "
    "данные — только с фиксированным seed, чтобы ввод был одинаковым "
    "при каждом запуске."
)
# the generator prints the killer input; output is capped by the sandbox file limit
GENERATOR_LIMITS = Limits(5000, 256, MAX_FILE_KB - 1)
NUMBER = re.compile(r"[-+]?\d+(\.\d+)?")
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


def _inconsistent(text: str) -> bool:
    """First line is a lone integer n, the rest are numbers and fewer than n.

    A lone n with nothing after it (n-th term tasks) and non-numeric data are
    left alone: no statement parsing, only this one cheap case."""
    first, _, rest = text.lstrip().partition("\n")
    tokens = rest.split()
    return (
        re.fullmatch(r"\d+", first.strip()) is not None
        and bool(tokens)
        and all(NUMBER.fullmatch(t) for t in tokens)
        and len(tokens) < int(first)
    )


async def _killer_input(sandbox: Sandbox, generator: str) -> str | None:
    """stdout of the generator, None when it failed or printed nothing."""
    [result] = await sandbox.run_many("python", generator, [""], GENERATOR_LIMITS)
    if result.status == "internal":
        raise SandboxUnavailable("песочница недоступна, повторите позже")
    if result.status != "ok" or not result.stdout.strip():
        log.info("killer generator failed: %s", result.status)
        return None
    return result.stdout


async def _accepted(sandbox: Sandbox, raw: Any, task: Task) -> list[dict[str, str]]:
    """Whitelisted {label, kind, input} items: an "expected" from the model is
    dropped here, a killer gets its input from its generator; repeats of a statement
    example or of an earlier test (up to whitespace) are dropped."""
    seen = {" ".join(ex["input"].split()) for ex in task.examples}
    tests = []
    for t in raw if isinstance(raw, list) else []:
        if not isinstance(t, dict) or t.get("kind") not in GEN_KINDS:
            continue
        field = "generator" if t["kind"] == "killer" else "input"
        if not isinstance(t.get(field), str):
            continue
        text = t[field]
        if (
            field == "generator"
            and (text := await _killer_input(sandbox, text)) is None
        ):
            continue
        if _inconsistent(text):
            log.info("test dropped, fewer numbers than n: %s", text[:80])
            continue
        if (key := " ".join(text.split())) in seen:
            log.info("test dropped, repeats an example or a test: %s", text[:80])
            continue
        seen.add(key)
        tests.append(
            {"label": str(t.get("label", "")), "kind": t["kind"], "input": text}
        )
    return tests


def _missing(tests: list[dict[str, str]]) -> dict[str, int]:
    have = Counter(t["kind"] for t in tests)
    return {k: n - have[k] for k, n in REQUIRED.items() if have[k] < n}


async def generate_test_inputs(
    llm: LLMClient, sandbox: Sandbox, task: Task, attempts: int = 3
) -> list[dict[str, str]]:
    """Items {label, kind, input}; asks again while a required kind is short
    (a failed killer generator or an inconsistent test counts as short).

    After `attempts` the most complete set is returned: the teacher adds the rest.
    """
    prompt = _task_prompt(task)
    best: list[dict[str, str]] = []
    for _ in range(attempts):
        try:
            answer = await llm.complete_json(TESTS_SYSTEM, prompt, TESTS_SCHEMA)
        except ValueError:  # not JSON: one more try
            continue
        tests = await _accepted(sandbox, answer.get("tests"), task)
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


def _failures(task: Task, results: list[RunResult]) -> dict[int, str]:
    """Number of each statement example the program fails -> what went wrong."""
    return {
        i: f
        for i, (ex, r) in enumerate(zip(task.examples, results, strict=True), 1)
        if (f := _failure(r, ex["output"]))
    }


def _for_model(failures: dict[int, str]) -> str:
    """With the output and the traceback: the model fixes its code by them; a
    person is told only the numbers."""
    return "; ".join(f"пример {i}: {f}" for i, f in failures.items())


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
    run_as = pick(lang, task.languages) or lang  # as fill_expected will run it
    error, failures = "", {}
    for _ in range(attempts):
        source = await llm.complete_code(CODE_SYSTEM, prompt, lang)
        results = await sandbox.run_many(run_as, source, stdins, _limits(task))
        if any(r.status == "internal" for r in results):
            # not the model's fault: asking it again only costs tokens
            raise SandboxUnavailable("песочница недоступна, повторите позже")
        failures = _failures(task, results)
        if not failures:
            return source
        error = _for_model(failures)
        prompt = (
            f"{_task_prompt(task, lang)}\n\nПрошлое решение:\n{source}\n"
            f"Оно не прошло примеры: {error}"
        )
    log.info("reference given up: %s", error)
    raise ReferenceGenerationError(
        f"Решение нейросети не проходит примеры: {', '.join(map(str, failures))}."
        " Попробуйте ещё раз"
    )


async def _run_reference(
    sandbox: Sandbox, task: Task, stdins: list[str]
) -> list[RunResult]:
    """The saved reference on these inputs, one batch; SandboxUnavailable when the
    sandbox fails on any of them."""
    if not task.reference_source or not task.reference_lang:
        raise ReferenceGenerationError("У задачи нет эталона")
    # the reference may be slower than the solutions the limit is set for
    # (Python against a C++ limit): give it 3x, within the sandbox maximum
    limits = Limits(min(task.time_limit_ms * 3, sandbox.max_time_ms), task.memory_mb)
    results = await sandbox.run_many(
        # a C++ reference goes as the task's C++ variant, C++ 20 when it takes that
        pick(task.reference_lang, task.languages) or task.reference_lang,
        task.reference_source,
        stdins,
        limits,
    )
    if any(r.status == "internal" for r in results):
        raise SandboxUnavailable("песочница недоступна, повторите позже")
    return results


def _apply_fill(test: TestCase, result: RunResult) -> None:
    """expected = what the reference printed; an example keeps its statement answer."""
    test.valid = result.status == "ok"
    reason = "" if test.valid else f"эталон: {result.status.upper()}"
    if test.kind == "example":
        if test.valid and not outputs_match(test.expected, result.stdout):
            test.valid = False
            reason = "эталон не совпал с ответом из условия"
    else:
        test.expected = result.stdout if test.valid else ""
    test.invalid_reason = reason
    # the answer is the reference's now: nothing left to choose between
    test.reference_output, test.ref_checked = None, True


async def fill_expected(
    sandbox: Sandbox, task: Task, tests: list[TestCase]
) -> list[TestCase]:
    """expected = output of the reference; a test it fails on becomes invalid.

    An example keeps the answer from the statement and is invalid when the
    reference prints something else."""
    results = await _run_reference(sandbox, task, [t.input for t in tests])
    for test, result in zip(tests, results, strict=True):
        _apply_fill(test, result)
    return tests


# what the teacher is shown next to their answer; GET is cut further for the page
REFERENCE_OUTPUT_MAX = 64 * 1024
MISMATCH = "ответ не совпадает с эталоном"
FORMAT_HINT = " — вход, вероятно, не по формату условия"


def _apply_check(test: TestCase, result: RunResult, examples_pass: bool) -> None:
    """The reference's verdict on a person's answer; the answer stays theirs."""
    test.ref_checked = True
    test.reference_output = None
    if result.status != "ok":
        test.valid = False
        test.invalid_reason = f"эталон: {result.status.upper()}"
        if result.status == "re" and examples_pass:
            test.invalid_reason += FORMAT_HINT
    elif outputs_match(test.expected, result.stdout):
        test.valid, test.invalid_reason = True, ""
    else:
        test.valid, test.invalid_reason = False, MISMATCH
        test.reference_output = result.stdout[:REFERENCE_OUTPUT_MAX]


async def check_answers(
    sandbox: Sandbox, task: Task, tests: list[TestCase], examples_pass: bool = False
) -> list[TestCase]:
    """Check answers a person wrote against the reference; expected stays theirs.

    A test the reference disagrees with becomes invalid and keeps what the
    reference printed, for the teacher to choose. examples_pass: the reference
    passes the statement examples (known from the saved example tests, not run
    again); then a crash on a test points at the test's input."""
    results = await _run_reference(sandbox, task, [t.input for t in tests])
    for test, result in zip(tests, results, strict=True):
        _apply_check(test, result, examples_pass)
    return tests


async def refill_and_check(
    sandbox: Sandbox, task: Task, refill: list[TestCase], own: list[TestCase]
) -> None:
    """A new reference in one run: `refill` (generated tests and examples) as
    fill_expected does, `own` (answers a person wrote) as check_answers does."""
    results = await _run_reference(sandbox, task, [t.input for t in (*refill, *own)])
    for test, result in zip(refill, results, strict=False):
        _apply_fill(test, result)
    examples = [t for t in refill if t.kind == "example"]
    examples_pass = bool(examples) and all(t.valid for t in examples)
    for test, result in zip(own, results[len(refill) :], strict=True):
        _apply_check(test, result, examples_pass)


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
