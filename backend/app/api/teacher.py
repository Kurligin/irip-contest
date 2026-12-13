"""Teacher API: practice and tasks, tests and reference, groups, runs, report,
grades and publication to the Moodle gradebook. Teachers of the practice's
course only, everyone else gets 403."""

import asyncio
import logging
import math
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Annotated, Any, Literal

import httpx
import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
)
from sqlalchemy import delete, distinct, func, inspect, select
from sqlalchemy.orm import Session, undefer

from app.analysis.constructs import CATALOG
from app.api.deps import current_user, require_teacher
from app.config import get_settings
from app.db import SessionLocal, get_session
from app.judging.grade import (
    effective_task_score,
    only_examples,
    pick_counted,
    primary_groups,
    snapshot_for_publish,
)
from app.judging.judge import invalidate_task_runs
from app.judging.testgen import (
    GEN_KINDS,
    REFERENCE_OUTPUT_MAX,
    ReferenceGenerationError,
    check_answers,
    fill_expected,
    generate_ai_solutions,
    generate_reference,
    generate_test_inputs,
    refill_and_check,
)
from app.llm import GigaChatClient, LLMClient, LLMUnavailable, OpenAIClient
from app.lti.ags import access_token, publish_score
from app.models import (
    LANGS,
    AiSolution,
    Analysis,
    BatchRun,
    CourseStudent,
    Grade,
    Group,
    GroupSettings,
    Membership,
    Practice,
    Submission,
    Task,
    TestCase,
    TestRun,
    User,
)
from app.moodle_ws import MoodleError, journal_grades, sync_groups
from app.queue import plan_nightly, schedule_batch
from app.sandbox import get_sandbox
from app.sandbox.base import Limits, Sandbox, SandboxUnavailable
from app.sandbox.langs import canonical, display_name, pick, variant

router = APIRouter(prefix="/api/teacher")
log = logging.getLogger("app.api.teacher")

SessionDep = Annotated[Session, Depends(get_session)]
UserDep = Annotated[User, Depends(current_user)]
SandboxLang = Literal["c", "cpp", "python", "go", "java"]


def _variant_key(key: str) -> str:
    """A language variant; an old value ("cpp") becomes its default variant."""
    try:
        return variant(key).key
    except KeyError:
        raise ValueError(f"unknown language: {key}") from None


VariantKeys = Annotated[
    list[Annotated[str, AfterValidator(_variant_key)]],
    AfterValidator(lambda keys: list(dict.fromkeys(keys))),
]
TestKind = Literal["example", "killer", "easy", "medium", "edge", "custom"]


# --- access ---------------------------------------------------------------


def teacher_practice(practice_id: int, user: UserDep, session: SessionDep) -> Practice:
    practice = session.get(Practice, practice_id)
    if practice is None:
        raise HTTPException(404, "Практика не найдена")
    require_teacher(user, practice.course_id, session)
    return practice


def teacher_task(task_id: int, user: UserDep, session: SessionDep) -> Task:
    task = session.get(Task, task_id)
    if task is None:
        raise HTTPException(404, "Задача не найдена")
    require_teacher(user, task.practice.course_id, session)
    return task


PracticeDep = Annotated[Practice, Depends(teacher_practice)]
TaskDep = Annotated[Task, Depends(teacher_task)]


def teacher_group(practice: PracticeDep, group_id: int, session: SessionDep) -> Group:
    group = session.get(Group, group_id)
    if group is None or group.course_id != practice.course_id:
        raise HTTPException(404, "Группа не найдена")
    return group


GroupDep = Annotated[Group, Depends(teacher_group)]


@lru_cache
def gigachat_client() -> GigaChatClient:
    """One per process: the client caches its access token."""
    s = get_settings()
    return GigaChatClient(
        s.gigachat_auth_key,
        s.gigachat_scope,
        s.llm_model,
        s.gigachat_base_url,
        s.gigachat_ca_file,
    )


def llm_dep() -> LLMClient:
    s = get_settings()
    if s.llm_provider == "gigachat":
        if not (s.gigachat_auth_key and s.llm_model):
            raise HTTPException(503, "Нейросеть не настроена")
        return gigachat_client()
    if not (s.llm_base_url and s.llm_model):
        raise HTTPException(503, "Нейросеть не настроена")
    return OpenAIClient(s.llm_base_url, s.llm_api_key, s.llm_model)


def sandbox_dep() -> Sandbox:
    return get_sandbox(get_settings())


LLMDep = Annotated[LLMClient, Depends(llm_dep)]
SandboxDep = Annotated[Sandbox, Depends(sandbox_dep)]


@contextmanager
def _services(session: Session) -> Iterator[None]:
    """Model and sandbox failures as HTTP errors; unsaved changes are dropped."""
    try:
        yield
    except LLMUnavailable as e:
        session.rollback()
        log.warning("model unavailable: %s", e)
        raise HTTPException(503, "Нейросеть недоступна, повторите позже") from e
    except SandboxUnavailable as e:
        session.rollback()
        raise HTTPException(503, "Песочница недоступна, повторите позже") from e
    except ReferenceGenerationError as e:
        session.rollback()
        raise HTTPException(422, str(e)) from e


# The model and the sandbox take seconds to minutes. While they are awaited no
# transaction is open and no row is locked: read into a detached copy, commit,
# await, then write in a short transaction over a fresh read.


def _detached(task: Task) -> Task:
    """The task's columns outside the session; reading it never hits the db."""
    return Task(**{a.key: getattr(task, a.key) for a in inspect(Task).column_attrs})


def _test_copy(test: TestCase) -> TestCase:
    return TestCase(kind=test.kind, input=test.input, expected=test.expected)


def _no_running_batch(session: Session, practice_id: int) -> None:
    """Tests, reference and limits are what a running batch judges by."""
    running = session.scalars(
        select(BatchRun.id).where(
            BatchRun.practice_id == practice_id, BatchRun.status == "running"
        )
    ).first()
    if running is not None:
        raise HTTPException(409, "Идёт проверка, попробуйте после её окончания")


def _fingerprint(
    task: Task, reference: bool = True, tests: list[TestCase] | None = None
) -> tuple[Any, ...]:
    """What the awaited result depends on; `tests`: the task's set in position
    order when it is at hand, not read again."""
    tests = task.tests if tests is None else tests
    rows = [(t.id, t.kind, t.input, t.expected) for t in tests]
    ref = (task.reference_lang, task.reference_source) if reference else ()
    return (*ref, task.time_limit_ms, task.memory_mb, task.examples, rows)


def _reread(
    session: Session, task_id: int, fingerprint: tuple[Any, ...], reference: bool = True
) -> Task:
    session.expire_all()
    task = session.get(Task, task_id)
    if task is None:
        raise HTTPException(404, "Задача не найдена")
    _no_running_batch(session, task.practice_id)
    if _fingerprint(task, reference) != fingerprint:
        raise HTTPException(409, "Задача изменилась, пока шла проверка, повторите")
    return task


# --- practice and tasks -----------------------------------------------------


class Example(BaseModel):
    input: str
    output: str


class TaskIn(BaseModel):
    title: str = Field(min_length=1)
    statement_md: str = ""
    examples: list[Example] = []
    # the sandbox's maximums: _check_sandbox, with the limit in its message
    time_limit_ms: int = Field(1000, gt=0)
    memory_mb: int = Field(256, gt=0)
    max_score: float = Field(gt=0)
    languages: VariantKeys = Field(default_factory=lambda: list(LANGS))
    scoring: Literal["proportional", "all_or_nothing"] = "proportional"
    starred: bool = False
    rules: dict[str, Any] | None = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    position: int
    title: str
    statement_md: str
    examples: list[dict[str, str]]
    time_limit_ms: int
    memory_mb: int
    max_score: float
    languages: Annotated[list[str], AfterValidator(canonical)]
    scoring: str
    starred: bool
    reference_lang: str | None
    reference_source: str | None
    rules: dict[str, Any]
    draft: bool = False
    draft_note: str = ""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def reference_name(self) -> str | None:
        """The reference's language with the version it runs on, "Python 3.12.3":
        the task's variant of it, as fill_expected runs it."""
        if not self.reference_lang:
            return None
        return display_name(
            pick(self.reference_lang, self.languages) or self.reference_lang
        )


class PracticeIn(BaseModel):
    title: str = Field(min_length=1)


class PracticeOut(BaseModel):
    id: int
    title: str
    course: str
    tasks: list[TaskOut]
    # construct ids for rules["forbidden"] and rules["passed_topics"]
    rule_catalog: dict[str, str] = CATALOG


def _practice_out(practice: Practice) -> PracticeOut:
    tasks = [TaskOut.model_validate(t) for t in practice.tasks]
    return PracticeOut(
        id=practice.id, title=practice.title, course=practice.course.title, tasks=tasks
    )


def _check_sandbox(body: TaskIn, sandbox: Sandbox) -> None:
    """What the task asks for, the current sandbox must run."""
    # canonical: the default ["cpp", "python"] is not validated into variants
    missing = [k for k in canonical(body.languages) if k not in sandbox.languages()]
    if missing:
        names = ", ".join(display_name(k) for k in missing)
        raise HTTPException(422, f"Песочница не запускает: {names}")
    if body.memory_mb > sandbox.max_memory_mb:
        raise HTTPException(
            422, f"Память — не больше {sandbox.max_memory_mb} МБ: это предел песочницы"
        )
    if body.time_limit_ms > sandbox.max_time_ms:
        seconds = f"{sandbox.max_time_ms / 1000:g}"
        raise HTTPException(422, f"Время — не больше {seconds} с: это предел песочницы")


def _apply_task(task: Task, body: TaskIn) -> None:
    for key, value in body.model_dump(exclude={"rules"}).items():
        setattr(task, key, value)
    if body.rules is not None:
        task.rules = body.rules


@router.get("/practices/{practice_id}")
def get_practice(practice: PracticeDep) -> PracticeOut:
    return _practice_out(practice)


@router.put("/practices/{practice_id}")
def put_practice(
    practice: PracticeDep, body: PracticeIn, session: SessionDep
) -> PracticeOut:
    practice.title = body.title
    session.commit()
    return _practice_out(practice)


@router.post("/practices/{practice_id}/tasks", status_code=201)
def create_task(
    practice: PracticeDep, body: TaskIn, sandbox: SandboxDep, session: SessionDep
) -> TaskOut:
    _check_sandbox(body, sandbox)
    position = max((t.position for t in practice.tasks), default=0) + 1
    task = Task(practice_id=practice.id, position=position, max_score=body.max_score)
    _apply_task(task, body)
    session.add(task)
    session.commit()
    session.expire(practice, ["tasks"])
    return TaskOut.model_validate(task)


@router.put("/tasks/{task_id}")
def put_task(
    task: TaskDep, body: TaskIn, sandbox: SandboxDep, session: SessionDep
) -> TaskOut:
    _check_sandbox(body, sandbox)
    limits_changed = (task.time_limit_ms, task.memory_mb) != (
        body.time_limit_ms,
        body.memory_mb,
    )
    if limits_changed:
        _no_running_batch(session, task.practice_id)
    _apply_task(task, body)
    if limits_changed:
        invalidate_task_runs(session, task.id)
    session.commit()
    return TaskOut.model_validate(task)


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task: TaskDep, session: SessionDep) -> Response:
    # student work is never deleted with a task
    if session.scalars(
        select(Submission.id).where(Submission.task_id == task.id)
    ).first():
        raise HTTPException(409, "У задачи есть отправки студентов, удалить нельзя")
    session.execute(delete(TestCase).where(TestCase.task_id == task.id))
    session.execute(delete(AiSolution).where(AiSolution.task_id == task.id))
    practice = task.practice
    session.delete(task)
    session.commit()
    session.expire(practice, ["tasks"])
    return Response(status_code=204)


# --- tests and reference ----------------------------------------------------


class TestBase(BaseModel):
    __test__ = False  # not a pytest class

    label: str = ""
    kind: TestKind
    valid: bool = True
    invalid_reason: str = ""


class TestIn(TestBase):
    # an existing test of the task: input/expected left out keep its text
    id: int | None = None
    input: str | None = None
    expected: str | None = None


class TestOut(TestBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    position: int
    input: str = ""
    expected: str = ""
    # what the reference printed where it disagrees with the teacher's answer
    reference_output: str | None = None
    # False: the answer waits for the reference, the sandbox was down
    ref_checked: bool = True


PREVIEW = 2000  # a killer input is up to ~4 MB; the full text is GET /tests/{id}


class TestPreview(TestOut):
    truncated: bool
    input_size: int
    expected_size: int


def _preview(test: TestCase) -> TestPreview:
    full = TestOut.model_validate(test)
    ref = test.reference_output
    return TestPreview(
        **full.model_dump(exclude={"input", "expected", "reference_output"}),
        input=test.input[:PREVIEW],
        expected=test.expected[:PREVIEW],
        reference_output=None if ref is None else ref[:PREVIEW],
        truncated=max(len(test.input), len(test.expected), len(ref or "")) > PREVIEW,
        input_size=len(test.input),
        expected_size=len(test.expected),
    )


def _tests_out(session: Session, task: Task) -> list[TestPreview]:
    session.expire(task, ["tests"])
    return [_preview(t) for t in task.tests]


@router.get("/tasks/{task_id}/tests")
def get_tests(task: TaskDep, session: SessionDep) -> list[TestPreview]:
    return _tests_out(session, task)


@router.get("/tests/{test_id}")
def get_test(test_id: int, user: UserDep, session: SessionDep) -> TestOut:
    test = session.get(TestCase, test_id)
    if test is None:
        raise HTTPException(404, "Тест не найден")
    teacher_task(test.task_id, user, session)
    return TestOut.model_validate(test)


@router.put("/tasks/{task_id}/tests")
async def put_tests(
    task: TaskDep, body: list[TestIn], sandbox: SandboxDep, session: SessionDep
) -> list[TestPreview]:
    """Replace the whole set. The expected given here is kept as the teacher wrote
    it; a new or changed one is checked by the reference, when the task has one."""
    # a killer is up to ~4 MB: reading and writing tests goes to a worker thread,
    # so the event loop (and student submissions) are not held up while it runs;
    # only the sandbox call stays on it
    pending = await run_in_threadpool(_save_tests, session, task, body)
    if pending is not None:
        await _check_own_answers(session, sandbox, task.id, pending)
    return await run_in_threadpool(_tests_out, session, task)


@dataclass
class _Pending:
    """Saved tests whose answers wait for the reference, with what the check needs:
    taken from the rows just written, not read back."""

    ids: list[int]
    copies: list[TestCase]
    task: Task  # detached
    examples_pass: bool
    fingerprint: tuple[Any, ...]


def _save_tests(session: Session, task: Task, body: list[TestIn]) -> _Pending | None:
    """The write of put_tests; the saved tests whose answers wait for the reference,
    None when there are none."""
    _no_running_batch(session, task.practice_id)
    old = {t.id: t for t in task.tests}
    rows, to_check = [], []
    for i, t in enumerate(body, 1):
        prev = old.get(t.id) if t.id is not None else None
        if t.id is not None and prev is None:
            raise HTTPException(404, "Тест не найден")
        data = t.model_dump(exclude={"id"})
        for key in ("input", "expected"):
            if data[key] is None:
                data[key] = getattr(prev, key) if prev else ""
        row = TestCase(task_id=task.id, position=i, **data)
        if prev is not None and (prev.input, prev.expected) == (
            row.input,
            row.expected,
        ):
            # the check's verdict is the server's: a tab loaded before it
            # must not clear (or set) the flag
            row.valid, row.invalid_reason = prev.valid, prev.invalid_reason
            row.reference_output, row.ref_checked = (
                prev.reference_output,
                prev.ref_checked,
            )
        else:
            if prev is not None and prev.kind in GEN_KINDS:
                if row.expected != prev.expected:
                    # the answer is the teacher's now: a new reference checks it
                    # instead of rewriting it
                    row.kind = "custom"
            _unchecked(row)
            # with no reference there is nothing to check the answer by
            row.ref_checked = not task.reference_source
        if not row.ref_checked:
            to_check.append(row)
        rows.append(row)
    invalidate_task_runs(session, task.id)
    session.execute(delete(TestCase).where(TestCase.task_id == task.id))
    session.add_all(rows)
    session.flush()  # the ids, for the check
    pending = None
    if to_check:
        # known from the saved examples: running them again costs a compile per input
        examples = [r for r in rows if r.kind == "example"]
        pending = _Pending(
            ids=[r.id for r in to_check],
            copies=[_test_copy(r) for r in to_check],
            task=_detached(task),
            examples_pass=bool(examples) and all(r.valid for r in examples),
            fingerprint=_fingerprint(task, tests=rows),
        )
    session.commit()
    # the app's sessions keep objects after commit: the list loaded above is stale
    session.expire(task, ["tests"])
    return pending


async def _check_own_answers(
    session: Session, sandbox: Sandbox, task_id: int, pending: _Pending
) -> None:
    """Saved tests: mark what the reference says of their answers.

    The tests are saved already: a sandbox failure leaves them unchecked (the next
    save tries again), a change or a run started meanwhile leaves them as they are.
    The session holds no connection while the sandbox works: the save committed."""
    try:
        await check_answers(
            sandbox, pending.task, pending.copies, pending.examples_pass
        )
    except SandboxUnavailable:
        log.warning("reference check of task %s: sandbox unavailable", task_id)
        return
    await run_in_threadpool(_store_answers, session, task_id, pending)


def _store_answers(session: Session, task_id: int, pending: _Pending) -> None:
    """The reference's verdicts onto the saved tests, unless they changed or a run
    is going."""
    try:
        task = _reread(session, task_id, pending.fingerprint)
    except HTTPException:
        return
    by_id = {t.id: t for t in task.tests}
    for test_id, checked in zip(pending.ids, pending.copies, strict=True):
        _mark(by_id[test_id], checked)
    # the save dropped the runs: any there now are of a batch that ran and finished
    # during the check, by the answers before it
    judged = (
        select(TestRun.submission_id)
        .join(Submission)
        .where(Submission.task_id == task_id)
        .limit(1)
    )
    if session.scalars(judged).first() is not None:
        invalidate_task_runs(session, task_id)
    session.commit()


def _mark(test: TestCase, checked: TestCase) -> None:
    """The reference's verdict on the teacher's answer; the answer stays."""
    test.valid, test.invalid_reason = checked.valid, checked.invalid_reason
    test.reference_output, test.ref_checked = checked.reference_output, True


def _unchecked(test: TestCase) -> None:
    """A teacher's answer waiting for the reference: counted, no flag yet."""
    test.valid, test.invalid_reason = True, ""
    test.reference_output, test.ref_checked = None, False


def teacher_test(test_id: int, user: UserDep, session: SessionDep) -> TestCase:
    test = session.get(TestCase, test_id)
    if test is None:
        raise HTTPException(404, "Тест не найден")
    teacher_task(test.task_id, user, session)
    return test


TestDep = Annotated[TestCase, Depends(teacher_test)]


def _settle(session: Session, test: TestCase, expected: str) -> TestPreview:
    """The teacher chose the answer: the test counts, no flag until it changes."""
    test.expected, test.valid, test.invalid_reason = expected, True, ""
    test.reference_output, test.ref_checked = None, True
    invalidate_task_runs(session, test.task_id)
    session.commit()
    return _preview(test)


@router.post("/tests/{test_id}/keep")
def keep_own_answer(test: TestDep, session: SessionDep) -> TestPreview:
    """«Оставить свой»: the reference disagrees, the teacher's answer stands."""
    _no_running_batch(session, test.task.practice_id)
    return _settle(session, test, test.expected)


@router.post("/tests/{test_id}/take-reference")
async def take_reference_answer(
    test: TestDep, sandbox: SandboxDep, session: SessionDep
) -> TestPreview:
    """«Взять ответ эталона»: the saved output when it is whole, else run it again."""
    task = test.task
    _no_running_batch(session, task.practice_id)
    if not task.reference_source:
        raise HTTPException(409, "Сначала сохраните эталонное решение")
    saved = test.reference_output
    if saved is not None and len(saved) < REFERENCE_OUTPUT_MAX:
        return _settle(session, test, saved)
    test_id, before = test.id, _fingerprint(task)
    copy, run = _detached(task), TestCase(kind="custom", input=test.input)
    session.commit()
    with _services(session):
        await fill_expected(sandbox, copy, [run])
    if not run.valid:
        raise HTTPException(409, f"Эталон не прошёл этот тест: {run.invalid_reason}")
    _reread(session, task.id, before)
    test = session.get(TestCase, test_id)
    assert test is not None
    return _settle(session, test, run.expected)


async def _store_ai_solutions(task_id: int, llm: LLMClient) -> None:
    """Background: baseline AI solutions for the suspicion analysis."""
    with SessionLocal() as session:
        task = session.get(Task, task_id)
        if task is None:
            return
        task = _detached(task)
        session.commit()  # the connection goes back to the pool while the model works
        try:
            solutions = await generate_ai_solutions(llm, task)
        except LLMUnavailable:
            log.warning("ai solutions for task %s: model unavailable", task_id)
            return
        # deleted meanwhile; get() would answer from the identity map
        if session.scalar(select(Task.id).where(Task.id == task_id)) is None:
            return
        session.execute(delete(AiSolution).where(AiSolution.task_id == task_id))
        session.add_all(solutions)
        session.commit()


@router.post("/tasks/{task_id}/tests/generate")
async def generate_tests(
    task: TaskDep,
    llm: LLMDep,
    sandbox: SandboxDep,
    session: SessionDep,
    background: BackgroundTasks,
) -> list[TestPreview]:
    """Examples of the statement first, then custom tests (kept), then a new
    generated set; expected comes from the saved reference."""
    if not task.reference_source:
        raise HTTPException(409, "Сначала сохраните эталонное решение")
    _no_running_batch(session, task.practice_id)
    task_id, before, copy = task.id, _fingerprint(task), _detached(task)
    session.commit()
    with _services(session):
        inputs = await generate_test_inputs(llm, sandbox, copy)
        if not inputs:
            raise HTTPException(503, "Нейросеть не вернула тесты, попробуйте ещё раз")
        examples = [
            TestCase(
                kind="example",
                label=f"Пример {i}",
                input=ex["input"],
                expected=ex["output"],
            )
            for i, ex in enumerate(copy.examples, 1)
        ]
        new = [TestCase(**x) for x in inputs]
        await fill_expected(sandbox, copy, [*examples, *new])
    task = _reread(session, task_id, before)
    custom = [t for t in task.tests if t.kind not in (*GEN_KINDS, "example")]
    invalidate_task_runs(session, task.id)
    for t in task.tests:
        if t not in custom:
            session.delete(t)
    session.flush()
    for i, t in enumerate([*examples, *custom, *new], 1):
        t.position = i
        t.task_id = task.id
    session.add_all([*examples, *new])
    session.commit()
    background.add_task(_store_ai_solutions, task.id, llm)
    return await run_in_threadpool(_tests_out, session, task)


class ReferenceIn(BaseModel):
    lang: SandboxLang
    source: str = Field(min_length=1)


class GeneratedReference(ReferenceIn):
    example_outputs: list[str]


@router.post("/tasks/{task_id}/reference/generate")
async def generate_reference_draft(
    task: TaskDep,
    llm: LLMDep,
    sandbox: SandboxDep,
    session: SessionDep,
    lang: Literal["python", "cpp"] = "python",
) -> GeneratedReference:
    """A draft that passes the examples; nothing is saved until PUT /reference."""
    task = _detached(task)
    session.commit()
    with _services(session):
        source = await generate_reference(llm, sandbox, task, lang)
        results = await sandbox.run_many(
            pick(lang, task.languages) or lang,
            source,
            [ex["input"] for ex in task.examples],
            Limits(task.time_limit_ms, task.memory_mb),
        )
        if any(r.status == "internal" for r in results):
            raise SandboxUnavailable("internal")
    return GeneratedReference(
        lang=lang, source=source, example_outputs=[r.stdout for r in results]
    )


@router.put("/tasks/{task_id}/reference")
async def put_reference(
    task: TaskDep, body: ReferenceIn, sandbox: SandboxDep, session: SessionDep
) -> TaskOut:
    """Save the reference, recompute expected of generated tests, recheck the
    examples with it and check the answers of custom tests (they stay)."""
    if not any(variant(k).base == body.lang for k in sandbox.languages()):
        raise HTTPException(422, f"Песочница не запускает: {display_name(body.lang)}")
    _no_running_batch(session, task.practice_id)
    before = _fingerprint(task, reference=False)
    ref = _detached(task)
    ref.reference_lang, ref.reference_source = body.lang, body.source
    checked = [t for t in task.tests if t.kind in (*GEN_KINDS, "example")]
    own = [t for t in task.tests if t.kind not in (*GEN_KINDS, "example")]
    task_id, ids, copies, own_ids, own_copies = (
        task.id,
        [t.id for t in checked],
        list(map(_test_copy, checked)),
        [t.id for t in own],
        list(map(_test_copy, own)),
    )
    session.commit()
    unchecked = False  # the sandbox is down and only custom answers wait for it
    with _services(session):
        try:
            if copies or own_copies:
                await refill_and_check(sandbox, ref, copies, own_copies)
        except SandboxUnavailable:
            if copies:  # their answers come from the reference: nothing to save
                raise
            unchecked = True
    task = _reread(session, task_id, before, reference=False)
    tests = {t.id: t for t in task.tests}
    for test_id, copy in zip(ids, copies, strict=True):
        test = tests[test_id]
        test.expected, test.valid = copy.expected, copy.valid
        test.invalid_reason = copy.invalid_reason
        test.reference_output, test.ref_checked = None, True
    for test_id, copy in zip(own_ids, own_copies, strict=True):
        if unchecked:
            _unchecked(tests[test_id])
        else:
            _mark(tests[test_id], copy)
    task.reference_lang, task.reference_source = body.lang, body.source
    invalidate_task_runs(session, task.id)
    session.commit()
    return TaskOut.model_validate(task)


# --- groups and runs --------------------------------------------------------


class GroupSettingsIn(BaseModel):
    group_id: int
    deadline: AwareDatetime | None = None
    strictness: Literal["soft", "normal", "strict"] = "normal"
    run_hour: int | None = Field(None, ge=0, le=23)


class GroupSettingsOut(GroupSettingsIn):
    name: str
    deadline: datetime | None = None
    students: int  # members of the group, as rows of its report
    submitted: int  # of them, sent at least one task of the practice


def _groups_out(session: Session, practice: Practice) -> list[GroupSettingsOut]:
    groups = session.scalars(
        select(Group).where(Group.course_id == practice.course_id).order_by(Group.id)
    ).all()
    ids = [g.id for g in groups]
    students = dict(
        session.execute(
            select(Membership.group_id, func.count())
            .where(Membership.group_id.in_(ids))
            .group_by(Membership.group_id)
        ).all()
    )
    submitted = dict(
        session.execute(
            select(Membership.group_id, func.count(distinct(Membership.user_id)))
            .join(Submission, Submission.user_id == Membership.user_id)
            .join(Task, Task.id == Submission.task_id)
            .where(Membership.group_id.in_(ids), Task.practice_id == practice.id)
            .group_by(Membership.group_id)
        ).all()
    )
    out = []
    for g in groups:
        gs = session.get(GroupSettings, (practice.id, g.id))
        out.append(
            GroupSettingsOut(
                group_id=g.id,
                name=g.name,
                deadline=gs.deadline if gs else None,
                strictness=gs.strictness if gs else "normal",
                # the hour the night run really takes (queue.plan_nightly)
                run_hour=(
                    get_settings().run_hour
                    if gs is None or gs.run_hour is None
                    else gs.run_hour
                ),
                students=students.get(g.id, 0),
                submitted=submitted.get(g.id, 0),
            )
        )
    return out


@router.get("/practices/{practice_id}/groups")
def get_groups(practice: PracticeDep, session: SessionDep) -> list[GroupSettingsOut]:
    return _groups_out(session, practice)


@router.put("/practices/{practice_id}/groups")
def put_groups(
    practice: PracticeDep, body: list[GroupSettingsIn], session: SessionDep
) -> list[GroupSettingsOut]:
    for item in body:
        teacher_group(practice, item.group_id, session)
    for item in body:
        key = (practice.id, item.group_id)
        gs = session.get(GroupSettings, key)
        plan = gs is None or (gs.deadline, gs.run_hour) != (
            item.deadline,
            item.run_hour,
        )
        gs = gs or GroupSettings(practice_id=practice.id, group_id=item.group_id)
        gs.deadline = item.deadline
        gs.strictness = item.strictness
        gs.run_hour = item.run_hour
        session.add(gs)
        session.flush()
        if plan:  # a strictness change alone must not start a run
            plan_nightly(session, practice.id, item.group_id)
    session.commit()
    return _groups_out(session, practice)


@router.post("/practices/{practice_id}/groups/sync")
async def sync_practice_groups(
    practice: PracticeDep, session: SessionDep
) -> dict[str, int]:
    try:
        count = await sync_groups(session, practice.course)
    except (MoodleError, httpx.HTTPError) as e:
        log.warning("group sync failed: %r", e)
        raise HTTPException(
            503, "Не удалось получить группы из СДО, повторите позже"
        ) from e
    return {"groups": count}


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    group_id: int
    scheduled_at: datetime
    nightly: bool
    status: str
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None


@router.post("/practices/{practice_id}/groups/{group_id}/run", status_code=201)
def run_now(practice: PracticeDep, group: GroupDep, session: SessionDep) -> RunOut:
    """A second click returns the manual run already queued or running."""
    batch = schedule_batch(session, practice.id, group.id, None)
    session.commit()
    return RunOut.model_validate(batch)


@router.get("/practices/{practice_id}/runs")
def list_runs(practice: PracticeDep, session: SessionDep) -> list[RunOut]:
    runs = session.scalars(
        select(BatchRun)
        .where(BatchRun.practice_id == practice.id)
        .order_by(BatchRun.id.desc())
    )
    return [RunOut.model_validate(r) for r in runs]


# --- report and submissions -------------------------------------------------


class UserRef(BaseModel):
    id: int
    name: str


class StyleReason(BaseModel):
    title: str  # «Имена»
    usual: str  # «короткие (i, n)»
    now: str  # «длинные (result, total)»


class Style(BaseModel):
    """The work against the student's own past ones: a note, never an
    accusation; `changed` is counted as a flag."""

    state: Literal["few", "usual", "changed"]  # few: too few past works to tell
    works: int  # past works it was compared with
    reasons: list[StyleReason]  # only for `changed`, the most noticeable first


class TaskResult(BaseModel):
    task_id: int
    submission_id: int | None
    passed: int
    total: int
    failed_labels: list[str]
    score: float | None  # by the run
    manual_score: float | None  # set by the teacher, wins over score
    late: bool
    ai_level: str | None
    findings: list[Any]
    similar_to: list[Any]
    only_examples: bool  # all examples pass, every hidden test fails
    reasons: list[Any]  # AI signs, each {text, ref?}: a list, not a joined string
    supported: bool | None  # False: the language is not analysed; None: no analysis
    submitted_at: datetime | None  # the counted submission
    style: Style | None  # None: nothing to compare (language, length, no analysis)


class ReportRow(BaseModel):
    user: UserRef
    tasks: list[TaskResult]
    prelim_score: float | None
    final_score: float | None
    comment: str | None
    locked_in_person: bool
    published_at: datetime | None


class Summary(BaseModel):
    works: int  # counted submissions
    flagged: int  # of them with any mark but being late


class Report(BaseModel):
    summary: Summary
    rows: list[ReportRow]


def _flagged(r: TaskResult) -> bool:
    return (
        (r.ai_level or "none") != "none"
        or bool(r.findings or r.similar_to)
        or r.only_examples
        or (r.style is not None and r.style.state == "changed")
    )


def _task_result(
    session: Session,
    task: Task,
    sub: Submission | None,
    grade: Grade | None,
    deadline: datetime | None,
) -> TaskResult:
    runs = sorted(sub.runs, key=lambda r: r.test.position) if sub else []
    analysis = session.get(Analysis, sub.id) if sub else None
    return TaskResult(
        task_id=task.id,
        submission_id=sub.id if sub else None,
        passed=sum(r.verdict == "OK" for r in runs),
        total=len(runs),
        failed_labels=[r.test.label for r in runs if r.verdict != "OK"],
        score=(grade.task_scores or {}).get(str(task.id)) if grade else None,
        manual_score=(
            (grade.manual_task_scores or {}).get(str(task.id)) if grade else None
        ),
        # by the current deadline: sub.late is only rewritten by a run
        late=sub is not None and deadline is not None and sub.created_at > deadline,
        ai_level=analysis.ai_level if analysis else None,
        findings=list(analysis.findings) if analysis else [],
        similar_to=list(analysis.similar_to) if analysis else [],
        only_examples=only_examples(
            [(r.test.kind, r.verdict) for r in runs if r.test.valid]
        ),
        reasons=list(analysis.reasons) if analysis else [],
        supported=analysis.supported if analysis else None,
        submitted_at=sub.created_at if sub else None,
        style=analysis.style if analysis else None,
    )


@router.get("/practices/{practice_id}/groups/{group_id}/report")
def report(
    practice: PracticeDep, group: GroupDep, session: SessionDep, flagged: bool = False
) -> Report:
    """Every student of the group, including those who never logged in; one
    whose primary group is another is judged by that group's deadline."""
    users = session.scalars(
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.group_id == group.id)
        .order_by(User.name, User.id)
    ).all()
    task_ids = [t.id for t in practice.live_tasks]
    subs: dict[tuple[int, int], list[Submission]] = {}
    for s in session.scalars(
        select(Submission).where(
            Submission.task_id.in_(task_ids),
            Submission.user_id.in_([u.id for u in users]),
        )
    ):
        subs.setdefault((s.user_id, s.task_id), []).append(s)
    grades = {
        g.user_id: g
        for g in session.scalars(select(Grade).where(Grade.practice_id == practice.id))
    }
    primary = primary_groups(practice.course_id)
    group_of = dict(
        session.execute(select(primary.c.user_id, primary.c.group_id)).all()
    )
    deadlines = {
        gs.group_id: gs.deadline
        for gs in session.scalars(
            select(GroupSettings).where(GroupSettings.practice_id == practice.id)
        )
    }
    rows = []
    for u in users:
        grade = grades.get(u.id)
        deadline = deadlines.get(group_of.get(u.id, group.id))
        tasks = [
            _task_result(
                session,
                t,
                pick_counted(subs.get((u.id, t.id), []), deadline)[0],
                grade,
                deadline,
            )
            for t in practice.live_tasks
        ]
        rows.append(
            ReportRow(
                user=UserRef(id=u.id, name=u.name),
                tasks=tasks,
                prelim_score=grade.prelim_score if grade else None,
                final_score=grade.final_score if grade else None,
                comment=(
                    grade.final_comment
                    if grade and grade.final_comment is not None
                    else grade.prelim_comment if grade else None
                ),
                locked_in_person=grade.locked_in_person if grade else False,
                published_at=grade.published_at if grade else None,
            )
        )
    results = [r for row in rows for r in row.tasks if r.submission_id is not None]
    summary = Summary(works=len(results), flagged=sum(map(_flagged, results)))
    if flagged:
        rows = [row for row in rows if any(map(_flagged, row.tasks))]
    return Report(summary=summary, rows=rows)


class TestVerdict(BaseModel):
    """A test of the work page: input, answer and the work's output where it failed,
    each cut to PREVIEW (a killer is up to ~4 MB); the full texts are
    GET /submissions/{id}/runs/{test_id}. Teachers only: hidden tests included."""

    __test__ = False  # not a pytest class

    id: int
    position: int
    label: str
    kind: str
    valid: bool = True
    invalid_reason: str = ""
    verdict: str | None = None
    time_ms: int | None = None
    memory_kb: int | None = None
    input: str = ""
    expected: str = ""
    output: str | None = None
    truncated: bool = False


class RunFull(BaseModel):
    input: str
    expected: str
    output: str | None


def _verdict(test: TestCase, run: TestRun | None) -> TestVerdict:
    output = run.output if run else None
    return TestVerdict(
        id=test.id,
        position=test.position,
        label=test.label,
        kind=test.kind,
        valid=test.valid,
        invalid_reason=test.invalid_reason,
        verdict=run.verdict if run else None,
        time_ms=run.time_ms if run else None,
        memory_kb=run.memory_kb if run else None,
        input=test.input[:PREVIEW],
        expected=test.expected[:PREVIEW],
        output=None if output is None else output[:PREVIEW],
        truncated=max(len(test.input), len(test.expected), len(output or "")) > PREVIEW,
    )


class SubmissionOut(BaseModel):
    id: int
    user: UserRef
    task_id: int
    lang: str
    lang_name: str  # "C++20, GCC 14.2"
    source: str
    filename: str
    created_at: datetime
    late: bool
    status: str
    tests: list[TestVerdict]
    ai_level: str | None
    findings: list[Any]
    reasons: list[Any]
    similar_to: list[Any]
    supported: bool | None  # False: the language is not analysed; None: no analysis
    style: Style | None


@router.get("/submissions/{submission_id}/runs/{test_id}")
def get_run(
    submission_id: int, test_id: int, user: UserDep, session: SessionDep
) -> RunFull:
    """«Показать полностью» on the work page: one test's full texts."""
    sub = session.get(Submission, submission_id)
    if sub is None:
        raise HTTPException(404, "Отправка не найдена")
    require_teacher(user, sub.task.practice.course_id, session)
    test = session.get(TestCase, test_id)
    if test is None or test.task_id != sub.task_id:
        raise HTTPException(404, "Тест не найден")
    run = session.get(TestRun, (sub.id, test.id))
    return RunFull(
        input=test.input, expected=test.expected, output=run.output if run else None
    )


@router.get("/submissions/{submission_id}")
def get_submission(
    submission_id: int, user: UserDep, session: SessionDep
) -> SubmissionOut:
    sub = session.get(Submission, submission_id)
    if sub is None:
        raise HTTPException(404, "Отправка не найдена")
    require_teacher(user, sub.task.practice.course_id, session)
    runs = {
        r.test_id: r
        for r in session.scalars(
            select(TestRun)
            .where(TestRun.submission_id == sub.id)
            .options(undefer(TestRun.output))  # deferred everywhere but here
        )
    }
    tests = [_verdict(t, runs.get(t.id)) for t in sub.task.tests]
    analysis = session.get(Analysis, sub.id)
    return SubmissionOut(
        id=sub.id,
        user=UserRef(id=sub.user.id, name=sub.user.name),
        task_id=sub.task_id,
        lang=sub.lang,
        lang_name=display_name(sub.lang),
        source=sub.source,
        filename=sub.filename,
        created_at=sub.created_at,
        late=sub.late,
        status=sub.status,
        tests=tests,
        ai_level=analysis.ai_level if analysis else None,
        findings=list(analysis.findings) if analysis else [],
        reasons=list(analysis.reasons) if analysis else [],
        similar_to=list(analysis.similar_to) if analysis else [],
        supported=analysis.supported if analysis else None,
        style=analysis.style if analysis else None,
    )


# --- grades and publication -------------------------------------------------


class GradeIn(BaseModel):
    final_score: float | None = Field(None, ge=0)
    # {task_id: score}; null drops the teacher's score of the task
    task_scores: dict[int, float | None] = {}
    final_comment: str | None = None
    locked_in_person: bool = False


class GradeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    practice_id: int
    prelim_score: float | None
    prelim_comment: str | None
    final_score: float | None
    final_comment: str | None
    manual_task_scores: dict[str, float]
    locked_in_person: bool
    published_at: datetime | None


@router.put("/grades/{user_id}/{practice_id}")
def put_grade(
    user_id: int, practice: PracticeDep, body: GradeIn, session: SessionDep
) -> GradeOut:
    """Only the fields sent are changed."""
    in_group = session.scalars(
        select(Membership.user_id)
        .join(Group, Group.id == Membership.group_id)
        .where(Membership.user_id == user_id, Group.course_id == practice.course_id)
    ).first()
    if (
        in_group is None
        and session.get(CourseStudent, (user_id, practice.course_id)) is None
    ):
        raise HTTPException(404, "Студент не найден")
    total = sum(t.max_score for t in practice.live_tasks)
    if body.final_score is not None and body.final_score > total:
        raise HTTPException(422, f"Балл больше максимума практики ({total:g})")
    tasks = {t.id: t for t in practice.live_tasks}
    for task_id, score in body.task_scores.items():
        if task_id not in tasks:
            raise HTTPException(422, "Задача не из этой практики")
        top = tasks[task_id].max_score
        if score is not None and not 0 <= score <= top:
            raise HTTPException(422, f"Балл задачи вне диапазона 0–{top:g}")
    grade = session.scalars(
        select(Grade).where(Grade.user_id == user_id, Grade.practice_id == practice.id)
    ).first() or Grade(user_id=user_id, practice_id=practice.id)
    sent = body.model_dump(exclude_unset=True, exclude={"task_scores"})
    for key, value in sent.items():
        setattr(grade, key, value)
    manual = dict(grade.manual_task_scores or {})
    for task_id, score in body.task_scores.items():
        if score is None:
            manual.pop(str(task_id), None)
        else:
            manual[str(task_id)] = score
    grade.manual_task_scores = manual
    # the total follows the tasks unless the teacher typed it in this request
    if sent.get("final_score") is None and (body.task_scores or "final_score" in sent):
        grade.final_score = (
            round(sum(effective_task_score(grade, t) or 0.0 for t in tasks), 2)
            if manual
            else None
        )
    session.add(grade)
    session.commit()
    return GradeOut.model_validate(grade)


class PublishOut(BaseModel):
    sent: int = 0
    unchanged: int = 0  # the journal already holds this score and comment
    skipped_locked: int = 0
    skipped_overridden: int = 0  # typed by hand in the Moodle gradebook
    failed: int = 0  # Moodle refused or the student never launched via LTI
    unchecked: int = 0  # of the sent: Moodle did not say if typed by hand


def _in_journal(
    entry: dict[str, Any], score: float, max_score: float, comment: str
) -> bool:
    """Sending the same again would add a row to the Moodle grade history."""
    raw, top = entry.get("graderaw"), entry.get("grademax")
    return (
        raw is not None
        and top is not None
        and max_score > 0
        # Moodle rescales to the item's maximum and keeps 5 decimals
        and math.isclose(raw, score * top / max_score, rel_tol=0, abs_tol=1e-5)
        and entry.get("feedback") == comment
    )


@router.post("/practices/{practice_id}/groups/{group_id}/publish")
def publish(practice: PracticeDep, group: GroupDep, session: SessionDep) -> PublishOut:
    """Send final ?? prelim of every graded student whose primary group this
    is; "in person" and typed by hand in the Moodle gradebook are never sent."""
    if not practice.lineitem_url:
        raise HTTPException(
            409, "Практика не связана с журналом: откройте её из Moodle заново"
        )
    max_score = sum(t.max_score for t in practice.live_tasks)
    primary = primary_groups(practice.course_id)
    grades = session.scalars(
        select(Grade)
        .join(primary, primary.c.user_id == Grade.user_id)
        .where(primary.c.group_id == group.id, Grade.practice_id == practice.id)
        .order_by(Grade.id)
    ).all()
    try:
        token = access_token()
    except (httpx.HTTPError, KeyError, ValueError, OSError, jwt.PyJWTError) as e:
        log.warning("gradebook token: %r", e)
        raise HTTPException(
            503, "СДО не выдало доступ к журналу оценок, сообщите администратору"
        ) from e
    try:
        journal = asyncio.run(
            journal_grades(practice.course, group, practice.lineitem_url)
        )
    except MoodleError as e:
        # still safe to send: Moodle keeps the grade and comment typed by hand
        # (moodle/README.md), only their count is lost
        log.warning("gradebook overrides: %s", e)
        journal = {}
    out = PublishOut()
    for grade in grades:
        if grade.locked_in_person:
            out.skipped_locked += 1
            continue
        score = grade.final_score
        if score is None:
            score = grade.prelim_score
        if score is None:
            continue
        comment = grade.final_comment
        if comment is None:
            comment = grade.prelim_comment
        comment = comment or ""
        entry = journal.get(grade.user.moodle_user_id or 0)
        if entry and entry["gradeisoverridden"]:
            out.skipped_overridden += 1
            continue
        if entry and _in_journal(entry, score, max_score, comment):
            out.unchanged += 1
        else:
            try:
                publish_score(
                    practice, grade.user, score, max_score, comment, token=token
                )
            except (ValueError, httpx.HTTPError) as e:
                log.warning("publish grade %s: %s", grade.id, e)
                out.failed += 1
                continue
            out.sent += 1
            out.unchecked += entry is None
        snapshot_for_publish(session, grade)
        session.commit()  # one by one: a later failure keeps what was sent
    return out
