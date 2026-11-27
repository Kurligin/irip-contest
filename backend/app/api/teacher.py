"""Teacher API: practice and tasks, tests and reference, groups, runs, report,
grades and publication to the Moodle gradebook. Teachers of the practice's
course only, everyone else gets 403."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import current_user, require_teacher
from app.config import get_settings
from app.db import SessionLocal, get_session
from app.judging.grade import pick_counted, snapshot_for_publish
from app.judging.judge import invalidate_task_runs
from app.judging.testgen import (
    GEN_KINDS,
    ReferenceGenerationError,
    fill_expected,
    generate_ai_solutions,
    generate_reference,
    generate_test_inputs,
)
from app.llm import LLMClient, LLMUnavailable, OpenAIClient
from app.lti.ags import publish_score
from app.models import (
    LANGS,
    AiSolution,
    Analysis,
    BatchRun,
    Grade,
    Group,
    GroupSettings,
    Membership,
    Practice,
    Submission,
    Task,
    TestCase,
    User,
)
from app.moodle_ws import MoodleError, sync_groups
from app.queue import plan_nightly, schedule_batch
from app.sandbox import get_sandbox
from app.sandbox.base import Limits, Sandbox, SandboxUnavailable
from app.sandbox.judge0 import MAX_CPU_S, MAX_MEMORY_KB

router = APIRouter(prefix="/api/teacher")
log = logging.getLogger("app.api.teacher")

SessionDep = Annotated[Session, Depends(get_session)]
UserDep = Annotated[User, Depends(current_user)]
SandboxLang = Literal["c", "cpp", "python", "go", "rust", "java"]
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


def llm_dep() -> LLMClient:
    s = get_settings()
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
        raise HTTPException(503, "Нейросеть недоступна, повторите позже") from e
    except SandboxUnavailable as e:
        session.rollback()
        raise HTTPException(503, "Песочница недоступна, повторите позже") from e
    except ReferenceGenerationError as e:
        session.rollback()
        raise HTTPException(422, str(e)) from e


# --- practice and tasks -----------------------------------------------------


class Example(BaseModel):
    input: str
    output: str


class TaskIn(BaseModel):
    title: str = Field(min_length=1)
    statement_md: str = ""
    examples: list[Example] = []
    # sandbox maximums, as in judge0._check
    time_limit_ms: int = Field(1000, gt=0, le=MAX_CPU_S * 1000)
    memory_mb: int = Field(256, gt=0, le=MAX_MEMORY_KB // 1024)
    max_score: float = Field(gt=0)
    languages: list[SandboxLang] = Field(default_factory=lambda: list(LANGS))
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
    languages: list[str]
    scoring: str
    starred: bool
    reference_lang: str | None
    reference_source: str | None
    rules: dict[str, Any]


class PracticeIn(BaseModel):
    title: str = Field(min_length=1)


class PracticeOut(BaseModel):
    id: int
    title: str
    tasks: list[TaskOut]


def _practice_out(practice: Practice) -> PracticeOut:
    tasks = [TaskOut.model_validate(t) for t in practice.tasks]
    return PracticeOut(id=practice.id, title=practice.title, tasks=tasks)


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
def create_task(practice: PracticeDep, body: TaskIn, session: SessionDep) -> TaskOut:
    position = max((t.position for t in practice.tasks), default=0) + 1
    task = Task(practice_id=practice.id, position=position, max_score=body.max_score)
    _apply_task(task, body)
    session.add(task)
    session.commit()
    session.expire(practice, ["tasks"])
    return TaskOut.model_validate(task)


@router.put("/tasks/{task_id}")
def put_task(task: TaskDep, body: TaskIn, session: SessionDep) -> TaskOut:
    limits = (task.time_limit_ms, task.memory_mb)
    _apply_task(task, body)
    if (task.time_limit_ms, task.memory_mb) != limits:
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


class TestIn(BaseModel):
    __test__ = False  # not a pytest class

    label: str = ""
    kind: TestKind
    input: str = ""
    expected: str = ""
    valid: bool = True
    invalid_reason: str = ""


class TestOut(TestIn):
    model_config = ConfigDict(from_attributes=True)

    id: int
    position: int


def _tests_out(session: Session, task: Task) -> list[TestOut]:
    session.expire(task, ["tests"])
    return [TestOut.model_validate(t) for t in task.tests]


@router.get("/tasks/{task_id}/tests")
def get_tests(task: TaskDep, session: SessionDep) -> list[TestOut]:
    return _tests_out(session, task)


@router.put("/tasks/{task_id}/tests")
def put_tests(task: TaskDep, body: list[TestIn], session: SessionDep) -> list[TestOut]:
    """Replace the whole set; the expected of every test given here is trusted."""
    invalidate_task_runs(session, task.id)
    session.execute(delete(TestCase).where(TestCase.task_id == task.id))
    session.add_all(
        TestCase(task_id=task.id, position=i, **t.model_dump())
        for i, t in enumerate(body, 1)
    )
    session.commit()
    return _tests_out(session, task)


async def _store_ai_solutions(task_id: int, llm: LLMClient) -> None:
    """Background: baseline AI solutions for the suspicion analysis."""
    with SessionLocal() as session:
        task = session.get(Task, task_id)
        if task is None:
            return
        try:
            solutions = await generate_ai_solutions(llm, task)
        except LLMUnavailable:
            log.warning("ai solutions for task %s: model unavailable", task_id)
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
) -> list[TestOut]:
    """Replace the generated tests (examples and custom ones stay); expected
    comes from the saved reference."""
    if not task.reference_source:
        raise HTTPException(409, "Сначала сохраните эталонное решение")
    kept = [t for t in task.tests if t.kind not in GEN_KINDS]
    with _services(session):
        inputs = await generate_test_inputs(llm, task)
        new = [TestCase(position=len(kept) + i, **x) for i, x in enumerate(inputs, 1)]
        await fill_expected(sandbox, task, new)
    invalidate_task_runs(session, task.id)
    for t in task.tests:
        if t.kind in GEN_KINDS:
            session.delete(t)
    for i, t in enumerate(kept, 1):
        t.position = i
    session.flush()
    for t in new:
        t.task_id = task.id
    session.add_all(new)
    session.commit()
    background.add_task(_store_ai_solutions, task.id, llm)
    return _tests_out(session, task)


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
    with _services(session):
        source = await generate_reference(llm, sandbox, task, lang)
        results = await sandbox.run_many(
            lang,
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
    """Save the reference and recompute expected of generated tests from it."""
    task.reference_lang = body.lang
    task.reference_source = body.source
    generated = [t for t in task.tests if t.kind in GEN_KINDS]
    if generated:
        with _services(session):
            await fill_expected(sandbox, task, generated)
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


def _groups_out(session: Session, practice: Practice) -> list[GroupSettingsOut]:
    groups = session.scalars(
        select(Group).where(Group.course_id == practice.course_id).order_by(Group.id)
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
                run_hour=gs.run_hour if gs else None,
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
        gs = session.get(GroupSettings, key) or GroupSettings(
            practice_id=practice.id, group_id=item.group_id
        )
        gs.deadline = item.deadline
        gs.strictness = item.strictness
        gs.run_hour = item.run_hour
        session.add(gs)
        session.flush()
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
        log.warning("group sync failed: %s", e)
        raise HTTPException(503, "Moodle недоступен, повторите позже") from e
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


class TaskResult(BaseModel):
    task_id: int
    submission_id: int | None
    passed: int
    total: int
    failed_labels: list[str]
    score: float | None
    late: bool
    ai_level: str | None
    findings: list[Any]
    similar_to: list[Any]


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
    flagged: int  # of them with a finding, AI suspicion or similarity


class Report(BaseModel):
    summary: Summary
    rows: list[ReportRow]


def _flagged(r: TaskResult) -> bool:
    return (r.ai_level or "none") != "none" or bool(r.findings or r.similar_to)


def _task_result(
    session: Session, task: Task, sub: Submission | None, grade: Grade | None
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
        late=sub.late if sub else False,
        ai_level=analysis.ai_level if analysis else None,
        findings=list(analysis.findings) if analysis else [],
        similar_to=list(analysis.similar_to) if analysis else [],
    )


@router.get("/practices/{practice_id}/groups/{group_id}/report")
def report(
    practice: PracticeDep, group: GroupDep, session: SessionDep, flagged: bool = False
) -> Report:
    """Every student of the group, including those who never logged in."""
    gs = session.get(GroupSettings, (practice.id, group.id))
    deadline = gs.deadline if gs else None
    users = session.scalars(
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.group_id == group.id)
        .order_by(User.name, User.id)
    ).all()
    task_ids = [t.id for t in practice.tasks]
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
    rows = []
    for u in users:
        grade = grades.get(u.id)
        tasks = [
            _task_result(
                session, t, pick_counted(subs.get((u.id, t.id), []), deadline)[0], grade
            )
            for t in practice.tasks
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


class TestVerdict(TestOut):
    verdict: str | None = None
    time_ms: int | None = None
    memory_kb: int | None = None


class SubmissionOut(BaseModel):
    id: int
    user: UserRef
    task_id: int
    lang: str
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


@router.get("/submissions/{submission_id}")
def get_submission(
    submission_id: int, user: UserDep, session: SessionDep
) -> SubmissionOut:
    sub = session.get(Submission, submission_id)
    if sub is None:
        raise HTTPException(404, "Отправка не найдена")
    require_teacher(user, sub.task.practice.course_id, session)
    runs = {r.test_id: r for r in sub.runs}
    tests = []
    for t in sub.task.tests:
        run = runs.get(t.id)
        tests.append(
            TestVerdict.model_validate(t).model_copy(
                update={
                    "verdict": run.verdict if run else None,
                    "time_ms": run.time_ms if run else None,
                    "memory_kb": run.memory_kb if run else None,
                }
            )
        )
    analysis = session.get(Analysis, sub.id)
    return SubmissionOut(
        id=sub.id,
        user=UserRef(id=sub.user.id, name=sub.user.name),
        task_id=sub.task_id,
        lang=sub.lang,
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
    )


# --- grades and publication -------------------------------------------------


class GradeIn(BaseModel):
    final_score: float | None = Field(None, ge=0)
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
    locked_in_person: bool
    published_at: datetime | None


@router.put("/grades/{user_id}/{practice_id}")
def put_grade(
    user_id: int, practice: PracticeDep, body: GradeIn, session: SessionDep
) -> GradeOut:
    """Only the fields sent are changed."""
    if session.get(User, user_id) is None:
        raise HTTPException(404, "Студент не найден")
    total = sum(t.max_score for t in practice.tasks)
    if body.final_score is not None and body.final_score > total:
        raise HTTPException(422, f"Балл больше максимума практики ({total:g})")
    grade = session.scalars(
        select(Grade).where(Grade.user_id == user_id, Grade.practice_id == practice.id)
    ).first() or Grade(user_id=user_id, practice_id=practice.id)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(grade, key, value)
    session.add(grade)
    session.commit()
    return GradeOut.model_validate(grade)


class PublishOut(BaseModel):
    sent: int = 0
    skipped_locked: int = 0
    skipped_overridden: int = 0
    failed: int = 0  # Moodle refused or the student never launched via LTI


@router.post("/practices/{practice_id}/groups/{group_id}/publish")
def publish(practice: PracticeDep, group: GroupDep, session: SessionDep) -> PublishOut:
    """Send final ?? prelim of every graded student; "in person" is never sent."""
    max_score = sum(t.max_score for t in practice.tasks)
    grades = session.scalars(
        select(Grade)
        .join(Membership, Membership.user_id == Grade.user_id)
        .where(Membership.group_id == group.id, Grade.practice_id == practice.id)
        .order_by(Grade.id)
    ).all()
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
        # skipped_overridden: a manual override check (GET {lineitem}/results)
        # goes here once docs/lti-findings.md answers whether Moodle overwrites it
        try:
            publish_score(practice, grade.user, score, max_score, comment or "")
        except (ValueError, httpx.HTTPError) as e:
            log.warning("publish grade %s: %s", grade.id, e)
            out.failed += 1
            continue
        snapshot_for_publish(session, grade)
        session.commit()  # one by one: a later failure keeps what was sent
        out.sent += 1
    return out
