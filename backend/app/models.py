from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Text,
    TypeDecorator,
    UniqueConstraint,
    inspect,
    text,
    update,
)
from sqlalchemy.engine import Connection, Dialect
from sqlalchemy.ext.mutable import MutableDict, MutableList
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.sandbox.langs import ALIASES, VARIANTS

LANGS = ("cpp", "python")
# rust stays for the CHECK constraint: rows saved under Judge0 may hold it;
# Jobe does not run it, such a run gets "internal"
SANDBOX_LANGS = ("c", "cpp", "python", "go", "rust", "java")
# a submission stores the variant it is run with; old rows keep the base language
SUBMISSION_LANGS = tuple(dict.fromkeys([*SANDBOX_LANGS, *ALIASES, *VARIANTS]))

# shortcut: only top-level changes are tracked (d[k] = v, l.append(x));
# nested ones like rules["forbidden"].append(x) need a reassignment
JSONDict = MutableDict.as_mutable(JSON)
JSONList = MutableList.as_mutable(JSON)


class UTCDateTime(TypeDecorator[datetime]):
    """Timezone-aware datetime on every backend (SQLite drops tzinfo on read)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(
        self, value: datetime | None, dialect: Dialect
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime is not allowed")
        return value.astimezone(UTC)

    def process_result_value(
        self, value: datetime | None, dialect: Dialect
    ) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


def _choice(name: str, *values: str) -> Enum:
    return Enum(
        *values, name=name, native_enum=False, create_constraint=True, length=32
    )


def _now() -> datetime:
    return datetime.now(UTC)


def _default_rules() -> dict[str, Any]:
    return {
        "forbidden": [],
        "passed_topics": None,
        "required_method": None,
        "forbidden_libs": [],
    }


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    lti_sub: Mapped[str | None] = mapped_column(unique=True)
    moodle_user_id: Mapped[int | None] = mapped_column(unique=True)
    name: Mapped[str] = mapped_column(default="")
    # role of the last launch, for display only; rights are in CourseTeacher
    is_teacher: Mapped[bool] = mapped_column(default=False)


class Course(Base):
    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(primary_key=True)
    lti_context_id: Mapped[str] = mapped_column(unique=True)
    title: Mapped[str] = mapped_column(default="")

    groups: Mapped[list["Group"]] = relationship(back_populates="course")
    practices: Mapped[list["Practice"]] = relationship(back_populates="course")


class CourseTeacher(Base):
    """Instructor role per course, written by every LTI launch into that course."""

    __tablename__ = "course_teachers"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), primary_key=True)


class CourseStudent(Base):
    """A student seen in a course by an LTI launch, with or without a group."""

    __tablename__ = "course_students"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), primary_key=True)


class Group(Base):
    __tablename__ = "groups"
    __table_args__ = (UniqueConstraint("course_id", "moodle_group_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"))
    moodle_group_id: Mapped[int | None]
    name: Mapped[str] = mapped_column(default="")

    course: Mapped[Course] = relationship(back_populates="groups")


class Membership(Base):
    __tablename__ = "memberships"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"), primary_key=True)


class Practice(Base):
    __tablename__ = "practices"

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"))
    lti_resource_link_id: Mapped[str] = mapped_column(unique=True)
    title: Mapped[str] = mapped_column(default="")
    lineitem_url: Mapped[str | None]

    course: Mapped[Course] = relationship(back_populates="practices")
    tasks: Mapped[list["Task"]] = relationship(
        back_populates="practice", order_by="Task.position"
    )
    # what students, runs, the report and grades see: drafts are left out
    live_tasks: Mapped[list["Task"]] = relationship(
        primaryjoin="and_(Task.practice_id == Practice.id, Task.draft.is_(False))",
        order_by="Task.position",
        viewonly=True,
    )


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    practice_id: Mapped[int] = mapped_column(ForeignKey("practices.id"))
    position: Mapped[int]
    title: Mapped[str]
    statement_md: Mapped[str] = mapped_column(Text, default="")
    examples: Mapped[list[dict[str, str]]] = mapped_column(JSONList, default=list)
    time_limit_ms: Mapped[int] = mapped_column(default=1000)
    memory_mb: Mapped[int] = mapped_column(default=256)
    max_score: Mapped[float]
    languages: Mapped[list[str]] = mapped_column(JSONList, default=lambda: list(LANGS))
    scoring: Mapped[str] = mapped_column(
        _choice("scoring", "proportional", "all_or_nothing"), default="proportional"
    )
    starred: Mapped[bool] = mapped_column(default=False)
    reference_lang: Mapped[str | None] = mapped_column(
        _choice("reference_lang", *SANDBOX_LANGS)
    )
    reference_source: Mapped[str | None] = mapped_column(Text)
    rules: Mapped[dict[str, Any]] = mapped_column(JSONDict, default=_default_rules)
    # generated from course materials and not yet published by the teacher
    draft: Mapped[bool] = mapped_column(default=False)
    draft_note: Mapped[str] = mapped_column(Text, default="")

    practice: Mapped[Practice] = relationship(back_populates="tasks")
    tests: Mapped[list["TestCase"]] = relationship(
        back_populates="task", order_by="TestCase.position"
    )


class TestCase(Base):
    __tablename__ = "test_cases"
    __test__ = False  # not a pytest class

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"))
    position: Mapped[int]
    label: Mapped[str] = mapped_column(default="")
    kind: Mapped[str] = mapped_column(
        _choice("test_kind", "example", "killer", "easy", "medium", "edge", "custom")
    )
    input: Mapped[str] = mapped_column(Text, default="")
    expected: Mapped[str] = mapped_column(Text, default="")
    valid: Mapped[bool] = mapped_column(default=True)
    invalid_reason: Mapped[str] = mapped_column(default="")  # e.g. "эталон: tle"
    # a teacher's answer the reference disagrees with: what the reference printed
    reference_output: Mapped[str | None] = mapped_column(Text)
    # False: the answer is to be checked by the reference, the sandbox was down
    ref_checked: Mapped[bool] = mapped_column(default=True)

    task: Mapped[Task] = relationship(back_populates="tests")


# columns added after the stand's tables were made; create_all keeps old tables as is
_NEW_COLUMNS = {
    "test_cases": {
        "reference_output": "TEXT",
        "ref_checked": "BOOLEAN NOT NULL DEFAULT TRUE",
    },
    "test_runs": {"output": "TEXT"},
    "analyses": {"style": "JSON", "style_features": "JSON"},
}


def lock_timeout(conn: Connection) -> None:
    """ALTER waits for an ACCESS EXCLUSIVE lock: an old worker mid-run would hang the
    app's start. On PostgreSQL give up after 5 s, for this transaction only."""
    if conn.dialect.name == "postgresql":
        conn.execute(text("SET LOCAL lock_timeout = '5s'"))


def sync_new_columns(conn: Connection) -> None:
    """Add the new columns of _NEW_COLUMNS to existing tables, once."""
    lock_timeout(conn)
    for table, columns in _NEW_COLUMNS.items():
        have = {c["name"] for c in inspect(conn).get_columns(table)}
        for name, ddl in columns.items():
            if name not in have:  # constants, not input
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


class GroupSettings(Base):
    __tablename__ = "group_settings"

    practice_id: Mapped[int] = mapped_column(
        ForeignKey("practices.id"), primary_key=True
    )
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"), primary_key=True)
    deadline: Mapped[datetime | None] = mapped_column(UTCDateTime)
    strictness: Mapped[str] = mapped_column(
        _choice("strictness", "soft", "normal", "strict"), default="normal"
    )
    run_hour: Mapped[int | None]


class Submission(Base):
    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"))
    lang: Mapped[str] = mapped_column(_choice("submission_lang", *SUBMISSION_LANGS))
    source: Mapped[str] = mapped_column(Text)
    filename: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now)
    late: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(
        _choice("submission_status", "uploaded", "judged", "error"),
        default="uploaded",
    )

    user: Mapped[User] = relationship()
    task: Mapped[Task] = relationship()
    runs: Mapped[list["TestRun"]] = relationship(back_populates="submission")


def sync_lang_check(conn: Connection) -> None:
    """Rewrite the CHECK of submissions.lang from SUBMISSION_LANGS on PostgreSQL.

    create_all keeps the CHECK of an existing table, so a variant added to langs.py
    would fail every insert with it; the list only grows, old rows still pass."""
    if conn.dialect.name != "postgresql":
        return  # SQLite: tests and local runs create the table anew
    lock_timeout(conn)
    values = ", ".join(f"'{v}'" for v in SUBMISSION_LANGS)  # constants, not input
    conn.execute(
        text("ALTER TABLE submissions DROP CONSTRAINT IF EXISTS submission_lang")
    )
    conn.execute(
        text(
            "ALTER TABLE submissions ADD CONSTRAINT submission_lang"
            f" CHECK (lang IN ({values}))"
        )
    )


class TestRun(Base):
    __tablename__ = "test_runs"
    __test__ = False  # not a pytest class

    submission_id: Mapped[int] = mapped_column(
        ForeignKey("submissions.id"), primary_key=True
    )
    test_id: Mapped[int] = mapped_column(ForeignKey("test_cases.id"), primary_key=True)
    verdict: Mapped[str]
    time_ms: Mapped[int | None]
    memory_kb: Mapped[int | None]
    # where the test failed: what the work printed (WA), its error (RE) or the
    # compiler's (CE), cut; the teacher's work page shows it, the student never
    # deferred: reports and snapshots read the runs of every student, only the work
    # page needs this
    output: Mapped[str | None] = mapped_column(Text, deferred=True)

    submission: Mapped[Submission] = relationship(back_populates="runs")
    test: Mapped[TestCase] = relationship()


class ExampleCheck(Base):
    """The statement examples run right after a submission: the student learns at
    once that it compiles and passes them. Apart from the nightly run: no grade, no
    journal, no TestRun. A new table: create_all makes it on an old stand too."""

    __tablename__ = "example_checks"

    submission_id: Mapped[int] = mapped_column(
        ForeignKey("submissions.id"), primary_key=True
    )
    status: Mapped[str] = mapped_column(
        _choice("example_check_status", "queued", "running", "done", "cancelled"),
        default="queued",
    )
    # passed, ce (does not compile), failed (failed_example), unavailable (sandbox)
    outcome: Mapped[str | None] = mapped_column(
        _choice("example_check_outcome", "passed", "ce", "failed", "unavailable")
    )
    failed_example: Mapped[int | None]  # the example's number in the statement
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    submission: Mapped[Submission] = relationship()


class Analysis(Base):
    __tablename__ = "analyses"

    submission_id: Mapped[int] = mapped_column(
        ForeignKey("submissions.id"), primary_key=True
    )
    findings: Mapped[list[Any]] = mapped_column(JSONList, default=list)
    ai_level: Mapped[str] = mapped_column(
        _choice("ai_level", "none", "weak", "strong"), default="none"
    )
    reasons: Mapped[list[Any]] = mapped_column(JSONList, default=list)
    similar_to: Mapped[list[Any]] = mapped_column(JSONList, default=list)
    supported: Mapped[bool] = mapped_column(default=True)
    # the work against the student's own past ones, for the teacher only; None: no
    # conclusion (another language, too short a work, not computed)
    style: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    # the numbers it is made of, so that past works are not parsed again
    style_features: Mapped[dict[str, Any] | None] = mapped_column(
        JSON(none_as_null=True), deferred=True
    )


class Grade(Base):
    __tablename__ = "grades"
    __table_args__ = (UniqueConstraint("user_id", "practice_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    practice_id: Mapped[int] = mapped_column(ForeignKey("practices.id"))
    task_scores: Mapped[dict[str, float]] = mapped_column(JSONDict, default=dict)
    # {task_id: score} set by the teacher; wins over task_scores of the run
    manual_task_scores: Mapped[dict[str, float]] = mapped_column(JSONDict, default=dict)
    prelim_score: Mapped[float | None]
    prelim_comment: Mapped[str | None] = mapped_column(Text)
    final_score: Mapped[float | None]
    final_comment: Mapped[str | None] = mapped_column(Text)
    locked_in_person: Mapped[bool] = mapped_column(default=False)
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # what the student sees: a snapshot taken by snapshot_for_publish
    published_score: Mapped[float | None]
    published_comment: Mapped[str | None] = mapped_column(Text)
    # {task_id: {"score": float | None, "submission_id": int | None, "verdicts": [..]}}
    published_details: Mapped[dict[str, Any]] = mapped_column(JSONDict, default=dict)

    user: Mapped[User] = relationship()
    practice: Mapped[Practice] = relationship()


class BatchRun(Base):
    __tablename__ = "batch_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    practice_id: Mapped[int] = mapped_column(ForeignKey("practices.id"))
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id"))
    scheduled_at: Mapped[datetime] = mapped_column(UTCDateTime)
    nightly: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(
        _choice("batch_status", "queued", "running", "done", "failed"),
        default="queued",
    )
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    error: Mapped[str | None] = mapped_column(Text)


class AiSolution(Base):
    __tablename__ = "ai_solutions"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"))
    lang: Mapped[str] = mapped_column(_choice("ai_solution_lang", *LANGS))
    source: Mapped[str] = mapped_column(Text)


class Material(Base):
    """Text of a course material: a Moodle file or page (cache) or a teacher's upload.

    Only the text is kept, never the file. A Moodle item is found by its key
    (`<cmid>:<filepath><filename>` or `<cmid>`) and re-read when timemodified moves.
    """

    __tablename__ = "materials"
    __table_args__ = (UniqueConstraint("course_id", "source", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"))
    # set for uploads: own materials belong to the practice they were added to
    practice_id: Mapped[int | None] = mapped_column(ForeignKey("practices.id"))
    source: Mapped[str] = mapped_column(_choice("material_source", "moodle", "upload"))
    key: Mapped[str] = mapped_column(Text, default="")
    timemodified: Mapped[int] = mapped_column(default=0)
    name: Mapped[str] = mapped_column(Text, default="")
    path: Mapped[str] = mapped_column(Text, default="")  # "Раздел / Папка"
    text: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now)


class GenerationJob(Base):
    """A background run of task generation from materials, polled by the teacher."""

    __tablename__ = "generation_jobs"
    # one run per practice at a time: two clicks at once get the second a 409
    __table_args__ = (
        Index(
            "generation_jobs_one_running",
            "practice_id",
            unique=True,
            sqlite_where=text("status = 'running'"),
            postgresql_where=text("status = 'running'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    practice_id: Mapped[int] = mapped_column(ForeignKey("practices.id"))
    status: Mapped[str] = mapped_column(
        _choice("generation_status", "running", "done", "failed"), default="running"
    )
    stage: Mapped[str] = mapped_column(
        Text, default=""
    )  # "Пишу условие задачи 1 из 2…"
    task_ids: Mapped[list[int]] = mapped_column(JSONList, default=list)
    skipped: Mapped[list[str]] = mapped_column(JSONList, default=list)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=_now)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


def sync_draft_columns(conn: Connection) -> None:
    """Add tasks.draft and tasks.draft_note to a table created before them.

    create_all never alters an existing table; both columns have defaults, so
    old rows become published tasks."""
    have = {c["name"] for c in inspect(conn).get_columns("tasks")}
    if "draft" not in have:
        conn.execute(
            text("ALTER TABLE tasks ADD COLUMN draft BOOLEAN NOT NULL DEFAULT false")
        )
    if "draft_note" not in have:
        conn.execute(
            text("ALTER TABLE tasks ADD COLUMN draft_note TEXT NOT NULL DEFAULT ''")
        )


def fail_interrupted_generations(conn: Connection) -> None:
    """On app start: runs left `running` were cut by the restart (they live in the
    app process), so they are failed. Not on the worker's start: the app may be
    generating right then."""
    conn.execute(
        update(GenerationJob)
        .where(GenerationJob.status == "running")
        .values(
            status="failed",
            error="Прервано перезапуском, запустите ещё раз",
            finished_at=datetime.now(UTC),
        )
    )


# app and worker start together and both sync: one waits for the other on PostgreSQL
_SCHEMA_LOCK = 7_310_001


def sync_schema(conn: Connection) -> None:
    """The stand has no migrations: bring an old database up to the models.

    Called on the start of the app and of the worker, whichever comes first: the
    worker reads tasks, test runs and example checks too. create_all makes the
    missing tables but never alters an existing one, hence the columns and the
    index of an old generation_jobs. Idempotent, in the caller's transaction."""
    lock_timeout(conn)
    if conn.dialect.name == "postgresql":
        conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _SCHEMA_LOCK})
    Base.metadata.create_all(conn)
    sync_lang_check(conn)
    sync_new_columns(conn)
    sync_draft_columns(conn)
    for index in GenerationJob.__table__.indexes:
        index.create(conn, checkfirst=True)
