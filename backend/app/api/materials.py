"""Teacher API: tasks from course materials. The course tree from Moodle, own
files, a background generation of draft tasks and their publication.
Teachers of the practice's course only, as the rest of /api/teacher."""

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from fastapi import UploadFile as FastAPIUploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import require_teacher
from app.api.teacher import (
    LLMDep,
    PracticeDep,
    SandboxDep,
    SessionDep,
    TaskDep,
    TaskOut,
    UserDep,
)
from app.config import get_settings
from app.db import SessionLocal
from app.judging.taskgen import Difficulty, DraftError, write_draft
from app.llm import LLMClient, LLMUnavailable
from app.materials import (
    MAX_FILE_BYTES,
    MAX_FILES,
    OVER_BUDGET,
    ExtractError,
    build_tree,
    course_tree,
    extract_text,
    read_moodle,
    select_fragments,
    text_leaves,
    within_budget,
)
from app.models import LANGS, GenerationJob, Material, Practice, Task
from app.moodle_ws import MoodleError
from app.sandbox.base import Sandbox, SandboxUnavailable
from app.sandbox.langs import canonical

router = APIRouter(prefix="/api/teacher")
log = logging.getLogger("app.api.materials")

# a run is cancelled after this; one cut by a restart is failed on start
TIMEOUT = timedelta(minutes=30)
UPLOAD_SUFFIXES = (".pdf", ".docx", ".pptx", ".txt", ".md")


# --- the course tree --------------------------------------------------------------


class NodeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str  # what material_ids of POST /generate take
    kind: str  # section | module | file
    type: str  # section, a Moodle module (page, folder, url...) or a file suffix
    name: str
    path: str  # "Раздел / Папка"
    has_text: bool  # false: shown grey, no checkbox
    checked: bool  # the section of this practice, checked by default
    children: list["NodeOut"]


class TreeOut(BaseModel):
    nodes: list[NodeOut]
    reason: str | None  # why the tree is empty: no token, no rights


@router.get("/practices/{practice_id}/materials/tree")
async def materials_tree(practice: PracticeDep, session: SessionDep) -> TreeOut:
    settings = get_settings()
    if not (settings.moodle_url and settings.moodle_ws_token):
        return TreeOut(nodes=[], reason="СДО не подключено: нет токена веб-сервисов")
    course = practice.course
    link = practice.lti_resource_link_id
    session.commit()  # no transaction open while Moodle answers
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            sections = await course_tree(client, course)
    except MoodleError as e:
        log.warning("course tree: %s", e)
        return TreeOut(
            nodes=[], reason="СДО не отдало материалы курса, нужен доступ к веб-сервису"
        )
    return TreeOut(
        nodes=[NodeOut.model_validate(n) for n in build_tree(sections, link)],
        reason=None,
    )


# --- own materials ----------------------------------------------------------------


class OwnOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int  # what own_ids of POST /generate take
    name: str
    chars: int
    created_at: datetime


def _own_out(m: Material) -> OwnOut:
    return OwnOut(id=m.id, name=m.name, chars=len(m.text), created_at=m.created_at)


@router.get("/practices/{practice_id}/materials/own")
def own_materials(practice: PracticeDep, session: SessionDep) -> list[OwnOut]:
    rows = session.scalars(
        select(Material)
        .where(Material.practice_id == practice.id, Material.source == "upload")
        .order_by(Material.id)
    )
    return [_own_out(m) for m in rows]


@router.post("/practices/{practice_id}/materials/own", status_code=201)
async def upload_material(
    practice: PracticeDep, session: SessionDep, file: FastAPIUploadFile
) -> OwnOut:
    """A PDF, DOCX, PPTX, TXT or MD file up to 20 MB; only its text is kept."""
    name = file.filename or "файл"
    if not name.lower().endswith(UPLOAD_SUFFIXES):
        raise HTTPException(422, "Нужен файл PDF, DOCX, PPTX, TXT или MD")
    data = await file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(413, "Файл больше 20 МБ")
    try:
        text = await asyncio.to_thread(extract_text, name, data)
    except ExtractError as e:
        raise HTTPException(422, f"Не удалось прочитать файл: {e}") from e
    row = Material(
        course_id=practice.course_id,
        practice_id=practice.id,
        source="upload",
        key=uuid.uuid4().hex,
        name=name,
        path="Свои материалы",
        text=text,
    )
    session.add(row)
    session.commit()
    return _own_out(row)


@router.delete("/materials/{material_id}", status_code=204)
def delete_material(material_id: int, user: UserDep, session: SessionDep) -> Response:
    row = session.get(Material, material_id)
    if row is None or row.source != "upload":
        raise HTTPException(404, "Материал не найден")
    require_teacher(user, row.course_id, session)
    session.delete(row)
    session.commit()
    return Response(status_code=204)


# --- generation -------------------------------------------------------------------


class GenerateIn(BaseModel):
    # a whole big section may be ticked: the budget cuts it, this only stops abuse
    material_ids: list[str] = Field(default_factory=list, max_length=5000)
    own_ids: list[int] = Field(default_factory=list, max_length=100)
    prompt: str = Field(min_length=3, max_length=4000)  # what the task checks
    difficulty: Difficulty = "medium"
    count: int = Field(1, ge=1, le=3)


class JobOut(BaseModel):
    id: int
    practice_id: int
    status: str  # running | done | failed
    stage: str  # «Пишу условие задачи 1 из 2…»
    task_ids: list[int]  # drafts made so far
    skipped: list[str]  # materials not read, tasks not made, with the reason
    error: str
    created_at: datetime
    finished_at: datetime | None


def _job_out(job: GenerationJob) -> JobOut:
    return JobOut(
        id=job.id,
        practice_id=job.practice_id,
        status=job.status,
        stage=job.stage,
        task_ids=list(job.task_ids),
        skipped=list(job.skipped),
        error=job.error,
        created_at=job.created_at,
        finished_at=job.finished_at,
    )


@router.post("/practices/{practice_id}/generate", status_code=202)
def generate(
    practice: PracticeDep,
    body: GenerateIn,
    llm: LLMDep,
    sandbox: SandboxDep,
    session: SessionDep,
    background: BackgroundTasks,
) -> JobOut:
    """Start making `count` draft tasks; poll GET /generation/{id}."""
    own = session.scalars(
        select(Material.id).where(
            Material.id.in_(body.own_ids),
            Material.practice_id == practice.id,
            Material.source == "upload",
        )
    ).all()
    if set(own) != set(body.own_ids):
        raise HTTPException(404, "Материал не найден")
    # a run lost without a word (cancelled task, failed final commit) would keep
    # the one-running index taken until a restart
    lost_before = datetime.now(UTC) - TIMEOUT - timedelta(minutes=5)
    session.execute(
        update(GenerationJob)
        .where(
            GenerationJob.practice_id == practice.id,
            GenerationJob.status == "running",
            GenerationJob.created_at < lost_before,
        )
        .values(status="failed", error="Генерация прервалась, запустите ещё раз")
    )
    job = GenerationJob(practice_id=practice.id, stage="Читаю материалы…")
    session.add(job)
    try:  # the one-running index, not a select: two clicks at once both see none
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Задачи уже создаются, дождитесь окончания") from None
    background.add_task(_run, job.id, body, llm, sandbox)
    return _job_out(job)


def _teacher_job(job_id: int, user: UserDep, session: SessionDep) -> GenerationJob:
    job = session.get(GenerationJob, job_id)
    if job is None:
        raise HTTPException(404, "Генерация не найдена")
    require_teacher(user, session.get_one(Practice, job.practice_id).course_id, session)
    return job


@router.get("/generation/{job_id}")
def generation_status(job: Annotated[GenerationJob, Depends(_teacher_job)]) -> JobOut:
    return _job_out(job)


@router.get("/practices/{practice_id}/generation")
def last_generation(practice: PracticeDep, session: SessionDep) -> JobOut | None:
    """The latest run of the practice, to show its status after a page reload."""
    job = session.scalars(
        select(GenerationJob)
        .where(GenerationJob.practice_id == practice.id)
        .order_by(GenerationJob.id.desc())
    ).first()
    return _job_out(job) if job else None


def _base_task(practice: Practice, sandbox: Sandbox) -> Task:
    """Languages, limits and points as in the practice's last task, cut to what
    the sandbox runs: a draft the sandbox refuses would fail every student."""
    last = practice.tasks[-1] if practice.tasks else None
    runs = canonical(sandbox.languages())
    languages = [k for k in canonical(last.languages if last else LANGS) if k in runs]
    return Task(
        practice_id=practice.id,
        position=0,
        title="",
        examples=[],
        languages=languages or [k for k in canonical(LANGS) if k in runs] or runs,
        time_limit_ms=min(last.time_limit_ms if last else 1000, sandbox.max_time_ms),
        memory_mb=min(last.memory_mb if last else 256, sandbox.max_memory_mb),
        max_score=last.max_score if last else 10.0,
        scoring=last.scoring if last else "proportional",
    )


async def _materials(
    session: Session, practice: Practice, body: GenerateIn, skipped: list[str]
) -> list[tuple[str, str]]:
    """Own materials first, then the course's, within the budget of one run."""
    own = [
        (m.name, m.text)
        for m in session.scalars(
            select(Material)
            .where(Material.id.in_(body.own_ids), Material.practice_id == practice.id)
            .order_by(Material.id)
        )
    ]
    texts: list[tuple[str, str]] = []
    settings = get_settings()
    if body.material_ids and not (settings.moodle_url and settings.moodle_ws_token):
        skipped.append("Материалы курса недоступны: нет доступа к СДО")
    elif body.material_ids:
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                sections = await course_tree(client, practice.course)
            tree = build_tree(sections, practice.lti_resource_link_id)
            leaves = text_leaves(tree, set(body.material_ids))
            room = max(0, MAX_FILES - len(own))  # not downloaded past the budget
            skipped += [f"{leaf.name}: {OVER_BUDGET}" for leaf in leaves[room:]]
            texts, failed = await read_moodle(session, practice.course, leaves[:room])
            skipped += failed
        except MoodleError as e:
            log.warning("materials of practice %s: %s", practice.id, e)
            skipped.append("материалы курса: СДО не ответило")
    return within_budget(own + texts, skipped)


async def _run(job_id: int, body: GenerateIn, llm: LLMClient, sandbox: Sandbox) -> None:
    """Background: drafts one by one, each saved as soon as it is ready."""
    with SessionLocal() as session:
        job = session.get_one(GenerationJob, job_id)
        practice = session.get_one(Practice, job.practice_id)
        skipped: list[str] = []

        def stage(text: str) -> None:
            job.stage = text
            session.commit()

        try:
            async with asyncio.timeout(TIMEOUT.total_seconds()):
                texts = await _materials(session, practice, body, skipped)
                fragments = await asyncio.to_thread(
                    select_fragments, body.prompt, texts
                )
                done: list[str] = []
                for i in range(1, body.count + 1):
                    of = f"задачи {i} из {body.count}"
                    stage(f"Пишу условие {of}…")
                    base = _base_task(practice, sandbox)
                    session.commit()
                    try:
                        draft = await write_draft(
                            llm,
                            sandbox,
                            base,
                            body.prompt,
                            fragments,
                            body.difficulty,
                            done,
                            lambda s, of=of: stage(f"{s} {of}…"),
                        )
                    except DraftError as e:
                        skipped.append(f"задача {i}: {e}")
                        continue
                    except ValueError as e:  # not JSON twice
                        log.warning("generation %s: %s", job_id, e)
                        skipped.append(f"задача {i}: нейросеть ответила не по форме")
                        continue
                    session.expire(practice, ["tasks"])
                    task = draft.task
                    task.position = (
                        max((t.position for t in practice.tasks), default=0) + 1
                    )
                    task.draft_note = "; ".join(draft.notes)
                    session.add(task)
                    session.flush()
                    for t in draft.tests:
                        t.task_id = task.id
                    session.add_all(draft.tests)
                    if draft.second is not None:
                        draft.second.task_id = task.id
                        session.add(draft.second)
                    job.task_ids = [*job.task_ids, task.id]
                    session.commit()
                    done.append(task.title)
            job.status = "done"
            job.stage = "Готово" if job.task_ids else "Задачи не получились"
        except TimeoutError:
            session.rollback()
            job.status = "failed"
            job.error = "Генерация шла дольше 30 минут, запустите ещё раз"
        except LLMUnavailable as e:
            session.rollback()
            log.warning("generation %s: model unavailable: %s", job_id, e)
            job.status, job.error = "failed", "Нейросеть недоступна, попробуйте позже"
        except SandboxUnavailable:
            session.rollback()
            job.status, job.error = "failed", "Песочница недоступна, попробуйте позже"
        except Exception:
            session.rollback()
            log.exception("generation %s failed", job_id)
            job.status, job.error = "failed", "Не удалось создать задачи"
        job.skipped = skipped
        job.finished_at = datetime.now(UTC)
        session.commit()


# --- publication ------------------------------------------------------------------


@router.post("/tasks/{task_id}/publish")
def publish_task(task: TaskDep, session: SessionDep) -> TaskOut:
    """Students see the task, runs judge it, the report and grades count it.
    Not without a reference and a working test: every run would end in error."""
    if not task.reference_source:
        raise HTTPException(409, "Нельзя опубликовать: у задачи нет эталона")
    if not any(t.valid for t in task.tests):
        raise HTTPException(
            409, "Нельзя опубликовать: нет ни одного теста, который проходит эталон"
        )
    task.draft, task.draft_note = False, ""
    session.commit()
    session.expire(task.practice, ["live_tasks"])
    return TaskOut.model_validate(task)
