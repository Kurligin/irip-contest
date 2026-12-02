"""A task draft from course materials: statement, examples, reference, tests and a
cross-check by a second independent solution.

The teacher's hint is what the task is about; fragments of the materials only say
what the students have covered. Requests to the model, per task: the draft, at most
one fix of the reference, the tests (1–3), the second solution.
"""

from dataclasses import dataclass, field
from typing import Any, Literal

from app.judging.compare import outputs_match
from app.judging.testgen import (
    CODE_SYSTEM,
    LANG_NAMES,
    _failure,
    _limits,
    _task_prompt,
    fill_expected,
    generate_test_inputs,
)
from app.llm import LLMClient
from app.models import AiSolution, Task, TestCase
from app.sandbox.base import Sandbox, SandboxUnavailable
from app.sandbox.langs import pick

Difficulty = Literal["easy", "medium", "hard"]
DIFFICULTY_TEXT = {
    "easy": "лёгкая: одна идея из материалов, небольшие ограничения",
    "medium": "средняя: стандартный алгоритм из материалов с аккуратной реализацией",
    "hard": "сложная (задача со звёздочкой): комбинация идей, жёсткие ограничения",
}

DRAFT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "statement_md": {"type": "string"},
        "examples": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "input": {"type": "string"},
                    "output": {"type": "string"},
                },
                "required": ["input", "output"],
            },
        },
        "reference": {"type": "string"},
    },
    "required": ["title", "statement_md", "examples", "reference"],
}

DRAFT_SYSTEM = (
    "Ты автор задач по программированию для студентов вуза. Составь одну задачу на "
    "ввод-вывод: программа читает stdin и пишет stdout. Главное — наводка "
    "преподавателя: задача проверяет ровно то, что он просит. Фрагменты материалов "
    "курса показывают, что студенты уже прошли: бери из них термины и обозначения, "
    "не требуй того, чего там нет, если наводка не говорит иначе. "
    "statement_md — условие в Markdown: легенда или постановка, разделы "
    "«Формат ввода», «Формат вывода» и «Ограничения» (размеры входа), формулы в $...$. "
    "examples — 2–3 примера, ввод и вывод ровно в формате условия. "
    "reference — полное правильное решение, только код без пояснений."
)


@dataclass
class Draft:
    """An unsaved task with its tests and a note for the teacher."""

    task: Task
    tests: list[TestCase] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    second: AiSolution | None = None


class DraftError(ValueError):
    """The model's draft misses something a task cannot do without."""


def _draft_prompt(
    hint: str,
    fragments: list[tuple[str, str]],
    difficulty: Difficulty,
    lang: str,
    done: list[str],
) -> str:
    parts = [
        f"Наводка преподавателя (главное):\n{hint}",
        f"Сложность: {DIFFICULTY_TEXT[difficulty]}.",
        f"Язык эталона: {LANG_NAMES.get(lang, lang)}.",
    ]
    if done:
        parts.append("Уже составлены задачи: " + "; ".join(done) + ". Нужна другая.")
    if fragments:
        parts.append(
            "Материалы курса (что прошли):\n\n"
            + "\n\n".join(f"### {name}\n{text}" for name, text in fragments)
        )
    return "\n\n".join(parts)


def _examples(raw: Any) -> list[dict[str, str]]:
    out = []
    for ex in raw if isinstance(raw, list) else []:
        if isinstance(ex, dict) and isinstance(ex.get("input"), str):
            output = ex.get("output")
            if isinstance(output, str) and output.strip():
                out.append({"input": ex["input"], "output": output})
    return out[:3]


def reference_lang(languages: list[str]) -> str:
    """Python unless the practice takes only C++ (or neither: then Python anyway)."""
    if pick("python", languages) is None and pick("cpp", languages) is not None:
        return "cpp"
    return "python"


async def _passes_examples(
    sandbox: Sandbox, task: Task, lang: str, source: str
) -> str | None:
    """None when the source passes every example, else what went wrong."""
    run_as = pick(lang, task.languages) or lang
    results = await sandbox.run_many(
        run_as, source, [ex["input"] for ex in task.examples], _limits(task)
    )
    if any(r.status == "internal" for r in results):
        raise SandboxUnavailable("песочница недоступна, повторите позже")
    failures = [
        f"пример {i}: {f}"
        for i, (ex, r) in enumerate(zip(task.examples, results, strict=True), 1)
        if (f := _failure(r, ex["output"]))
    ]
    return "; ".join(failures) or None


async def write_draft(
    llm: LLMClient,
    sandbox: Sandbox,
    base: Task,
    hint: str,
    fragments: list[tuple[str, str]],
    difficulty: Difficulty,
    done: list[str],
    stage: Any = None,
) -> Draft:
    """`base` carries practice_id, position, languages, limits and max_score;
    `stage(text)` is told what is going on. LLMUnavailable and SandboxUnavailable
    pass through: the caller stops the whole run on them."""
    say = stage or (lambda _: None)
    lang = reference_lang(base.languages)
    data = await llm.complete_json(
        DRAFT_SYSTEM,
        _draft_prompt(hint, fragments, difficulty, lang, done),
        DRAFT_SCHEMA,
    )
    title = str(data.get("title") or "").strip()
    statement = str(data.get("statement_md") or "").strip()
    examples = _examples(data.get("examples"))
    source = data.get("reference")
    if not title or not statement or not examples:
        raise DraftError("нейросеть вернула задачу без названия, условия или примеров")
    task = base
    task.title, task.statement_md, task.examples = title[:200], statement, examples
    task.starred = difficulty == "hard"
    task.draft = True
    draft = Draft(task)

    say("Проверяю эталон")
    error = (
        await _passes_examples(sandbox, task, lang, source)
        if isinstance(source, str) and source.strip()
        else "эталона нет"
    )
    if error:  # one fix with the error text
        source = await llm.complete_code(
            CODE_SYSTEM,
            f"{_task_prompt(task, lang)}\n\nПрошлое решение:\n{source}\n"
            f"Оно не прошло примеры: {error}",
            lang,
        )
        error = await _passes_examples(sandbox, task, lang, source)
    if error:
        draft.notes.append(f"эталон не прошёл примеры: {error[:300]}")
        return draft
    task.reference_lang, task.reference_source = lang, source

    say("Составляю тесты")
    inputs = await generate_test_inputs(llm, sandbox, task)
    tests = [
        TestCase(
            kind="example",
            label=f"Пример {i}",
            input=ex["input"],
            expected=ex["output"],
        )
        for i, ex in enumerate(examples, 1)
    ] + [TestCase(**x) for x in inputs]
    await fill_expected(sandbox, task, tests)
    for i, t in enumerate(tests, 1):
        t.position = i
    draft.tests = tests
    if not inputs:
        draft.notes.append("нейросеть не составила тесты, добавьте их вручную")
    if broken := [t.position for t in tests if not t.valid]:
        draft.notes.append(f"эталон не прошёл тесты {', '.join(map(str, broken))}")

    say("Сверяю второе решение")
    second = await llm.complete_code(CODE_SYSTEM, _task_prompt(task, lang), lang)
    draft.second = AiSolution(lang=lang, source=second)
    valid = [t for t in tests if t.valid]
    results = await sandbox.run_many(
        pick(lang, task.languages) or lang,
        second,
        [t.input for t in valid],
        _limits(task),
    )
    if any(r.status == "internal" for r in results):
        raise SandboxUnavailable("песочница недоступна, повторите позже")
    differ = [
        t.position
        for t, r in zip(valid, results, strict=True)
        if r.status != "ok" or not outputs_match(t.expected, r.stdout)
    ]
    if differ:
        draft.notes.append(
            f"решения расходятся на тестах {', '.join(map(str, differ[:10]))}"
            + (" и других" if len(differ) > 10 else "")
        )
    return draft
