from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.api.deps import current_user
from app.api.languages import sandbox_dep
from app.db import get_session
from app.judging.examples import enqueue, retry_unavailable
from app.judging.grade import pick_counted, primary_group_id
from app.judging.source import decode_source, lang_from_filename, notebook_to_script
from app.models import (
    CourseStudent,
    CourseTeacher,
    ExampleCheck,
    Grade,
    Group,
    GroupSettings,
    Practice,
    Submission,
    Task,
    User,
)
from app.sandbox.base import Sandbox
from app.sandbox.langs import (
    ALIASES,
    VARIANTS,
    base_lang,
    canonical,
    display_name,
    pick,
)

router = APIRouter(prefix="/api")

MAX_BYTES = 256 * 1024
WAITING = "Ожидает проверки"
JUDGED = "Проверено"
NOT_COUNTED = "Не засчитывается: есть более поздняя отправка"
NOT_COUNTED_LATE = "Не засчитывается: сдано после дедлайна"

UserDep = Annotated[User, Depends(current_user)]
SessionDep = Annotated[Session, Depends(get_session)]


class Published(BaseModel):
    score: float | None
    comment: str | None
    # when it was published: a newer submission is not in it
    at: datetime | None = None


class Progress(BaseModel):
    solved: int
    total: int


class TaskItem(BaseModel):
    id: int
    position: int
    title: str
    max_score: float
    starred: bool
    solved: bool
    submitted: bool
    score: float | None  # published only


class PracticeOut(BaseModel):
    id: int
    title: str
    course: str
    deadline: datetime | None
    tasks: list[TaskItem]
    progress: Progress
    published: Published | None


class LangOut(BaseModel):
    key: str  # variant: "cpp20"
    name: str  # with the version: "C++20, GCC 14.2"
    base: str  # language of the file extension: "cpp"


class TaskOut(BaseModel):
    id: int
    practice_id: int
    position: int
    title: str
    statement_md: str
    examples: list[dict[str, str]]
    time_limit_ms: int
    memory_mb: int
    max_score: float
    starred: bool
    languages: list[str]
    # names carry the versions of our Jobe image (langs.VARIANTS); /api/languages
    # has the ones the running sandbox reports
    variants: list[LangOut]


class Examples(BaseModel):
    """How the statement examples went right after the submission."""

    state: str  # queued, running, passed, ce, failed, unavailable
    text: str


EXAMPLES_TEXT = {
    "queued": "Проверяем примеры…",
    "running": "Проверяем примеры…",
    "passed": "Примеры пройдены, полная проверка — ночью",
    "ce": "Не компилируется",
    "unavailable": "Проверка примеров недоступна",
}


def _examples(check: ExampleCheck | None) -> Examples | None:
    """None: no examples in the task, or a newer submission replaced this one."""
    if check is None or check.status == "cancelled":
        return None
    state = check.outcome if check.status == "done" else check.status
    if state == "failed":
        return Examples(state=state, text=f"Не проходит пример {check.failed_example}")
    return Examples(state=state or "queued", text=EXAMPLES_TEXT[state or "queued"])


class Created(BaseModel):
    id: int
    created_at: datetime
    status_text: str
    lang: str  # the variant it is run with
    lang_name: str  # "C++20, GCC 14.2"
    examples: Examples | None = None
    # the same solution as the last one: this is that submission, nothing was added
    already_sent: bool = False


class HistoryItem(BaseModel):
    id: int
    created_at: datetime
    lang: str
    lang_name: str  # "C++20, GCC 14.2"
    filename: str
    late: bool
    counted: bool  # the one that is graded
    status_text: str
    verdicts: list[str] | None
    examples: Examples | None = None


class History(BaseModel):
    score: float | None
    submissions: list[HistoryItem]


class Code(BaseModel):
    lang: str
    source: str


@dataclass
class Upload:
    lang: str | None
    source: str
    filename: str


def _too_large() -> HTTPException:
    return HTTPException(413, "Файл больше 256 КБ")


async def read_upload(request: Request) -> Upload:
    """The solution from a multipart `file` field or a JSON `{lang, source}` body."""
    if request.headers.get("content-type", "").startswith("multipart/form-data"):
        # shortcut: Starlette spools the whole file to disk before we see it;
        # cap the request body in the reverse proxy
        form = await request.form(max_files=1, max_fields=5)
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise HTTPException(422, "Приложите файл с решением")
        chosen = form.get("lang")  # the variant picked; none — by the extension
        data = await file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise _too_large()
        name = file.filename or ""
        text = decode_source(data)
        if name.lower().endswith(".ipynb"):
            try:
                # a big notebook takes a while: keep the event loop free
                text = await run_in_threadpool(notebook_to_script, text)
            except (ValueError, AttributeError, TypeError, RecursionError) as e:
                raise HTTPException(422, "Не удалось прочитать ноутбук") from e
        by_name = lang_from_filename(name)
        if not isinstance(chosen, str) or not chosen:
            return Upload(by_name, text, name)
        if by_name and by_name != base_lang(chosen):
            raise HTTPException(422, "Расширение файла не подходит к выбранному языку")
        return Upload(chosen, text, name)
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > 4 * MAX_BYTES:  # JSON escaping can grow the source
            raise _too_large()
    try:
        code = Code.model_validate_json(body)
    except ValidationError as e:
        raise HTTPException(422, "Ожидается JSON с полями lang и source") from e
    if len(code.source.encode()) > MAX_BYTES:
        raise _too_large()
    # Postgres text cannot hold NUL, files drop it in decode_source too
    return Upload(code.lang, code.source.replace("\x00", ""), "")


def _open_practice(
    user: User, practice_id: int, session: Session
) -> tuple[Practice, Group | None]:
    """The practice and the user's group in its course; 403 for strangers."""
    practice = session.get(Practice, practice_id)
    if practice is None:
        raise HTTPException(404, "Практика не найдена")
    group_id = primary_group_id(session, user.id, practice.course_id)
    group = session.get(Group, group_id) if group_id else None
    if group is None and not (
        session.get(CourseStudent, (user.id, practice.course_id))
        or session.get(CourseTeacher, (user.id, practice.course_id))
    ):
        raise HTTPException(403, "Нет доступа к этой практике")
    return practice, group


def _open_task(user: User, task_id: int, session: Session) -> tuple[Task, Group | None]:
    task = session.get(Task, task_id)
    if task is None:
        raise HTTPException(404, "Задача не найдена")
    practice, group = _open_practice(user, task.practice_id, session)
    # a draft exists for its course teachers only
    if task.draft and not session.get(CourseTeacher, (user.id, practice.course_id)):
        raise HTTPException(404, "Задача не найдена")
    return task, group


def _published_grade(user: User, practice_id: int, session: Session) -> Grade | None:
    grade = session.scalars(
        select(Grade).where(Grade.user_id == user.id, Grade.practice_id == practice_id)
    ).first()
    return grade if grade is not None and grade.published_at is not None else None


def _submissions(user: User, task: Task, session: Session) -> list[Submission]:
    """The user's submissions of the task, the newest first."""
    return list(
        session.scalars(
            select(Submission)
            .where(Submission.user_id == user.id, Submission.task_id == task.id)
            .order_by(Submission.created_at.desc(), Submission.id.desc())
        )
    )


def _status(sub: Submission, counted: Submission | None) -> str:
    """Without published verdicts: `counted` is pick_counted's choice."""
    if counted is None or sub is counted:
        return WAITING
    newer = (counted.created_at, counted.id) > (sub.created_at, sub.id)
    # only a late one can be newer than the counted one
    return NOT_COUNTED if newer else NOT_COUNTED_LATE


@router.get("/practices/{practice_id}")
def get_practice(practice_id: int, user: UserDep, session: SessionDep) -> PracticeOut:
    practice, group = _open_practice(user, practice_id, session)
    grade = _published_grade(user, practice_id, session)
    settings = session.get(GroupSettings, (practice_id, group.id)) if group else None
    submitted = set(
        session.scalars(
            select(Submission.task_id).where(
                Submission.user_id == user.id,
                Submission.task_id.in_([t.id for t in practice.live_tasks]),
            )
        )
    )
    details: dict[str, Any] = grade.published_details if grade else {}
    scores = {k: v["score"] for k, v in details.items() if v["score"] is not None}
    tasks = [
        TaskItem(
            id=t.id,
            position=t.position,
            title=t.title,
            max_score=t.max_score,
            starred=t.starred,
            solved=scores.get(str(t.id), 0) >= t.max_score,
            submitted=t.id in submitted,
            score=scores.get(str(t.id)),
        )
        for t in practice.live_tasks
    ]
    return PracticeOut(
        id=practice.id,
        title=practice.title,
        course=practice.course.title,
        deadline=settings.deadline if settings else None,
        tasks=tasks,
        progress=Progress(solved=sum(t.solved for t in tasks), total=len(tasks)),
        published=(
            Published(
                score=grade.published_score,
                comment=grade.published_comment,
                at=grade.published_at,
            )
            if grade
            else None
        ),
    )


def _lang_out(key: str) -> LangOut:
    v = VARIANTS[key]
    return LangOut(key=key, name=v.name, base=v.base)


@router.get("/tasks/{task_id}")
def get_task(task_id: int, user: UserDep, session: SessionDep) -> TaskOut:
    task, _ = _open_task(user, task_id, session)
    return TaskOut(
        id=task.id,
        practice_id=task.practice_id,
        position=task.position,
        title=task.title,
        statement_md=task.statement_md,
        examples=list(task.examples),
        time_limit_ms=task.time_limit_ms,
        memory_mb=task.memory_mb,
        max_score=task.max_score,
        starred=task.starred,
        languages=canonical(task.languages),
        variants=[_lang_out(key) for key in canonical(task.languages)],
    )


@router.post("/tasks/{task_id}/submissions", status_code=201)
def submit(
    task_id: int,
    user: UserDep,  # before upload: anonymous bodies are not read
    upload: Annotated[Upload, Depends(read_upload)],
    session: SessionDep,
    sandbox: Annotated[Sandbox, Depends(sandbox_dep)],
    response: Response,
) -> Created:
    """A new submission, or 200 and the last one when it is the same solution."""
    task, group = _open_task(user, task_id, session)
    allowed = ", ".join(VARIANTS[key].name for key in canonical(task.languages))
    if upload.lang is None:
        raise HTTPException(
            422, f"Не удалось определить язык по расширению файла. Можно: {allowed}"
        )
    lang = pick(upload.lang, task.languages)
    if lang is None:
        raise HTTPException(422, f"Этот язык не принимается в задаче. Можно: {allowed}")
    runs = sandbox.languages()
    if lang not in runs:
        # a task saved with a variant our Jobe image does not run
        left = [VARIANTS[key].name for key in canonical(task.languages) if key in runs]
        raise HTTPException(
            422,
            f"{VARIANTS[lang].name} сейчас не проверяется: песочница его не запускает."
            f" Можно: {', '.join(left) or 'ничего, сообщите преподавателю'}",
        )
    if not upload.source.strip():
        raise HTTPException(422, "Решение пустое")
    settings = (
        session.get(GroupSettings, (task.practice_id, group.id)) if group else None
    )
    deadline = settings.deadline if settings else None
    # two clicks at once: the second waits here and then sees the first's submission.
    # NO KEY UPDATE: a running batch holds a key share on the row till its end
    session.execute(
        select(User.id).where(User.id == user.id).with_for_update(key_share=True)
    )
    earlier = _submissions(user, task, session)
    last = earlier[0] if earlier else None
    if last and (ALIASES.get(last.lang, last.lang), last.source) == (
        lang,
        upload.source,
    ):
        check = retry_unavailable(session, last)
        session.commit()
        response.status_code = 200
        return Created(
            id=last.id,
            created_at=last.created_at,
            status_text=_status(last, pick_counted(earlier, deadline)[0]),
            lang=lang,
            lang_name=display_name(lang),
            examples=_examples(check),
            already_sent=True,
        )
    now = datetime.now(UTC)
    sub = Submission(
        user_id=user.id,
        task_id=task.id,
        lang=lang,
        source=upload.source,
        filename=upload.filename,
        created_at=now,
        late=deadline is not None and now > deadline,
    )
    session.add(sub)
    session.flush()
    # the worker runs the statement examples soon: feedback before the nightly run
    check = enqueue(session, sub)
    session.commit()
    return Created(
        id=sub.id,
        created_at=sub.created_at,
        status_text=_status(sub, pick_counted([sub, *earlier], deadline)[0]),
        lang=lang,
        lang_name=display_name(lang),
        examples=_examples(check),
    )


@router.get("/tasks/{task_id}/submissions")
def history(task_id: int, user: UserDep, session: SessionDep) -> History:
    task, group = _open_task(user, task_id, session)
    grade = _published_grade(user, task.practice_id, session)
    subs = _submissions(user, task, session)
    # verdicts come from the publication snapshot only, never from later reruns
    snap = grade.published_details.get(str(task.id), {}) if grade else {}
    settings = (
        session.get(GroupSettings, (task.practice_id, group.id)) if group else None
    )
    counted, _ = pick_counted(subs, settings.deadline if settings else None)
    checks = {
        c.submission_id: c
        for c in session.scalars(
            select(ExampleCheck).where(
                ExampleCheck.submission_id.in_([s.id for s in subs])
            )
        )
    }
    items = []
    for s in subs:
        verdicts = snap["verdicts"] if s.id == snap.get("submission_id") else None
        items.append(
            HistoryItem(
                id=s.id,
                created_at=s.created_at,
                lang=ALIASES.get(s.lang, s.lang),
                lang_name=display_name(s.lang),
                filename=s.filename,
                late=s.late,
                counted=s is counted,
                status_text=JUDGED if verdicts else _status(s, counted),
                verdicts=verdicts,
                examples=_examples(checks.get(s.id)),
            )
        )
    return History(score=snap.get("score"), submissions=items)
