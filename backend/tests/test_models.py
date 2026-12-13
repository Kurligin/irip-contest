from datetime import UTC, datetime
from unittest import mock

import pytest
from sqlalchemy import Connection, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Analysis,
    Course,
    CourseTeacher,
    GenerationJob,
    Grade,
    Group,
    Practice,
    Submission,
    Task,
    TestCase,
    TestRun,
    User,
)


def _practice(session: Session) -> Practice:
    course = Course(lti_context_id="ctx-1", title="Algorithms")
    practice = Practice(course=course, lti_resource_link_id="rl-1", title="Practice 1")
    session.add(practice)
    session.flush()
    return practice


def test_full_chain_persists(session: Session) -> None:
    practice = _practice(session)
    task = Task(
        practice=practice,
        position=1,
        title="Sum",
        statement_md="Add two numbers",
        examples=[{"input": "1 2\n", "output": "3\n"}],
        max_score=10.0,
    )
    test = TestCase(
        task=task, position=1, label="ex1", kind="example", input="1 2\n", expected="3"
    )
    user = User(lti_sub="sub-1", moodle_user_id=42, name="Ivan", is_teacher=False)
    submission = Submission(
        user=user, task=task, lang="python", source="print(3)", filename="a.py"
    )
    run = TestRun(submission=submission, test=test, verdict="OK", time_ms=5)
    grade = Grade(user=user, practice=practice, task_scores={"1": 10.0})
    session.add_all([run, grade])
    session.commit()
    session.expunge_all()

    got = session.scalars(select(Grade)).one()
    assert got.final_score is None
    assert got.locked_in_person is False
    assert got.task_scores == {"1": 10.0}
    got_task = session.scalars(select(Task)).one()
    assert got_task.time_limit_ms == 1000
    assert got_task.memory_mb == 256
    assert got_task.languages == ["cpp", "python"]
    assert got_task.scoring == "proportional"
    assert got_task.rules["forbidden"] == []
    assert got_task.practice.course.title == "Algorithms"
    got_sub = session.scalars(select(Submission)).one()
    assert got_sub.status == "uploaded"
    assert got_sub.late is False
    assert got_sub.created_at.tzinfo is not None
    assert got_sub.runs[0].test.expected == "3"
    assert got_sub.user.name == "Ivan"


def test_grade_unique_per_user_practice(session: Session) -> None:
    practice = _practice(session)
    user = User(name="Ivan")
    session.add_all([Grade(user=user, practice=practice)])
    session.commit()
    session.add(Grade(user=user, practice=practice))
    with pytest.raises(IntegrityError):
        session.commit()


def test_enum_values_checked(session: Session) -> None:
    practice = _practice(session)
    session.add(
        Task(practice=practice, position=1, title="T", max_score=1.0, scoring="bogus")
    )
    with pytest.raises(IntegrityError):
        session.commit()


def test_datetimes_keep_timezone(session: Session) -> None:
    practice = _practice(session)
    user = User(name="Ivan")
    when = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
    grade = Grade(user=user, practice=practice, published_at=when)
    session.add(grade)
    session.commit()
    session.expunge_all()
    assert session.scalars(select(Grade)).one().published_at == when


def test_submission_accepts_go(session: Session) -> None:
    task = Task(
        practice=_practice(session),
        position=1,
        title="T",
        statement_md="",
        max_score=1.0,
    )
    user = User(lti_sub="sub-go", name="S", is_teacher=False)
    session.add(
        Submission(
            user=user, task=task, lang="go", source="package main", filename="a.go"
        )
    )
    session.commit()
    assert session.scalars(select(Submission)).one().lang == "go"


def test_json_changes_in_place_persist(session: Session) -> None:
    practice = _practice(session)
    user = User(name="Ivan")
    task = Task(practice=practice, position=1, title="T", max_score=1.0)
    grade = Grade(user=user, practice=practice)
    submission = Submission(user=user, task=task, lang="python", source="")
    session.add_all([grade, submission])
    session.flush()
    analysis = Analysis(submission_id=submission.id)
    session.add(analysis)
    session.commit()

    grade.task_scores["1"] = 5.0
    task.rules["forbidden"] = ["sort"]
    task.languages.append("go")
    task.examples.append({"input": "1", "output": "1"})
    analysis.findings.append("loop")
    analysis.reasons.append("style")
    analysis.similar_to.append(7)
    session.commit()
    session.expunge_all()

    assert session.scalars(select(Grade)).one().task_scores == {"1": 5.0}
    got_task = session.scalars(select(Task)).one()
    assert got_task.rules["forbidden"] == ["sort"]
    assert got_task.languages == ["cpp", "python", "go"]
    assert got_task.examples == [{"input": "1", "output": "1"}]
    got = session.scalars(select(Analysis)).one()
    assert (got.findings, got.reasons, got.similar_to) == (["loop"], ["style"], [7])


def test_foreign_keys_enforced(session: Session) -> None:
    session.add(Submission(user_id=999, task_id=999, lang="python", source=""))
    with pytest.raises(IntegrityError):
        session.commit()


def test_group_unique_per_course(session: Session) -> None:
    course = Course(lti_context_id="ctx-g")
    session.add_all([Group(course=course, moodle_group_id=5)])
    session.commit()
    session.add(Group(course=course, moodle_group_id=5))
    with pytest.raises(IntegrityError):
        session.commit()


def test_course_teacher_unique_per_user_course(session: Session) -> None:
    user, course = User(lti_sub="t"), Course(lti_context_id="ctx-t")
    session.add_all([user, course])
    session.flush()
    session.add(CourseTeacher(user_id=user.id, course_id=course.id))
    session.commit()
    session.add(CourseTeacher(user_id=user.id, course_id=course.id))
    with pytest.raises(IntegrityError):
        session.commit()


def test_moodle_user_id_unique(session: Session) -> None:
    session.add_all([User(moodle_user_id=7, name="A"), User(moodle_user_id=7, name="")])
    with pytest.raises(IntegrityError):
        session.commit()


class _Conn:
    """Records the SQL a function runs; dialect name as given."""

    def __init__(self, dialect: str) -> None:
        self.dialect = type("D", (), {"name": dialect})()
        self.sql: list[str] = []

    def execute(self, statement: object) -> None:
        self.sql.append(str(statement))


def test_lang_check_rewritten_on_postgres() -> None:
    from app.models import sync_lang_check
    from app.sandbox.langs import ALIASES, VARIANTS

    conn = _Conn("postgresql")
    sync_lang_check(conn)  # type: ignore[arg-type]
    timeout, drop, add = conn.sql
    # an old worker mid-run holds the table: give up instead of hanging the start
    assert timeout == "SET LOCAL lock_timeout = '5s'"
    assert "DROP CONSTRAINT IF EXISTS submission_lang" in drop
    assert "ADD CONSTRAINT submission_lang CHECK (lang IN (" in add
    # new variants and the values old rows were stored with
    for key in [*VARIANTS, *ALIASES, "c", "cpp", "python", "go", "rust", "java"]:
        assert f"'{key}'" in add


def test_test_case_columns_added_to_an_old_table() -> None:
    """A stand made before reference_output/ref_checked gets them on start,
    old rows count as checked; a second start changes nothing. The same for the
    student's style in analyses: an old row has none."""
    from sqlalchemy import create_engine, inspect, text

    from app.models import sync_new_columns

    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE test_cases (id INTEGER PRIMARY KEY, task_id INTEGER,"
                " position INTEGER, label VARCHAR, kind VARCHAR(32), input TEXT,"
                " expected TEXT, valid BOOLEAN, invalid_reason VARCHAR)"
            )
        )
        conn.execute(
            text("INSERT INTO test_cases VALUES (1, 1, 1, '', 'custom', '', '', 1, '')")
        )
        conn.execute(
            text(
                "CREATE TABLE test_runs (submission_id INTEGER, test_id INTEGER,"
                " verdict VARCHAR, time_ms INTEGER, memory_kb INTEGER)"
            )
        )
        conn.execute(text("CREATE TABLE analyses (submission_id INTEGER)"))
        conn.execute(text("INSERT INTO analyses VALUES (1)"))
        sync_new_columns(conn)
        sync_new_columns(conn)
        columns = {c["name"] for c in inspect(conn).get_columns("test_cases")}
        run_columns = {c["name"] for c in inspect(conn).get_columns("test_runs")}
        row = conn.execute(
            text("SELECT reference_output, ref_checked FROM test_cases")
        ).one()
        old = conn.execute(select(Analysis.style, Analysis.style_features)).one()
    assert {"reference_output", "ref_checked"} <= columns
    assert row.reference_output is None and row.ref_checked == 1
    assert tuple(old) == (None, None)
    # the student's output on a failed test, for the teacher's work page
    assert "output" in run_columns


def test_lock_timeout_only_on_postgres() -> None:
    from app.models import lock_timeout

    pg, lite = _Conn("postgresql"), _Conn("sqlite")
    lock_timeout(pg)  # type: ignore[arg-type]
    lock_timeout(lite)  # type: ignore[arg-type]
    assert pg.sql == ["SET LOCAL lock_timeout = '5s'"] and lite.sql == []


def test_new_columns_wait_for_the_lock_no_longer_than_the_timeout() -> None:
    from unittest import mock

    from sqlalchemy import create_engine

    from app import models

    engine = create_engine("sqlite://")
    models.Base.metadata.create_all(engine)
    with (
        mock.patch.object(models, "lock_timeout") as timeout,
        engine.begin() as conn,
    ):
        models.sync_new_columns(conn)
    timeout.assert_called_once()


def test_lang_check_untouched_on_sqlite(session: Session) -> None:
    from app.models import sync_lang_check

    conn = _Conn("sqlite")
    sync_lang_check(conn)  # type: ignore[arg-type]
    assert conn.sql == []
    # and the table made by create_all takes a variant
    practice = _practice(session)
    user = User(name="s")
    task = Task(practice=practice, position=1, title="t", max_score=1)
    session.add_all([user, task])
    session.flush()
    session.add(Submission(user_id=user.id, task_id=task.id, lang="cpp20", source=""))
    session.flush()


def test_draft_columns_added_to_an_old_tasks_table() -> None:
    from sqlalchemy import create_engine, inspect, text

    from app.models import sync_draft_columns

    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT)"))
        conn.execute(text("INSERT INTO tasks (id, title) VALUES (1, 'old')"))
        sync_draft_columns(conn)
        sync_draft_columns(conn)  # idempotent
        columns = {c["name"] for c in inspect(conn).get_columns("tasks")}
        row = conn.execute(text("SELECT draft, draft_note FROM tasks")).one()
    assert {"draft", "draft_note"} <= columns
    assert tuple(row) == (0, "")  # old tasks stay published


def test_one_running_generation_per_practice(session: Session) -> None:
    practice = _practice(session)
    session.add_all(
        [
            GenerationJob(practice_id=practice.id, status="done"),
            GenerationJob(practice_id=practice.id, status="failed"),
            GenerationJob(practice_id=practice.id),
        ]
    )
    session.flush()
    session.add(GenerationJob(practice_id=practice.id))
    with pytest.raises(IntegrityError):
        session.flush()


def _old_generation_jobs(conn: Connection) -> None:
    """The table as the first version made it: no index."""
    conn.execute(
        text(
            "CREATE TABLE generation_jobs (id INTEGER PRIMARY KEY, practice_id "
            "INTEGER, status VARCHAR(32), stage TEXT, task_ids JSON, skipped "
            "JSON, error TEXT, created_at DATETIME, finished_at DATETIME)"
        )
    )


def test_app_start_fails_interrupted_generations() -> None:
    from sqlalchemy import create_engine

    from app.models import fail_interrupted_generations

    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        _old_generation_jobs(conn)
        conn.execute(
            text(
                "INSERT INTO generation_jobs (id, practice_id, status, error) "
                "VALUES (1, 7, 'running', ''), (2, 7, 'running', ''), "
                "(3, 7, 'done', '')"
            )
        )
        fail_interrupted_generations(conn)
        rows = conn.execute(
            text("SELECT status, error FROM generation_jobs ORDER BY id")
        ).all()
    assert [tuple(r) for r in rows] == [
        ("failed", "Прервано перезапуском, запустите ещё раз"),
        ("failed", "Прервано перезапуском, запустите ещё раз"),
        ("done", ""),
    ]


def test_schema_sync_brings_an_old_database_up() -> None:
    """One function for the app and the worker: new tables, the columns added
    after the stand's tables were made and the index of an old generation_jobs."""
    from sqlalchemy import create_engine, inspect

    from app import models

    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        _old_generation_jobs(conn)
        conn.execute(text("CREATE TABLE tasks (id INTEGER PRIMARY KEY, title TEXT)"))
        conn.execute(text("CREATE TABLE test_cases (id INTEGER PRIMARY KEY)"))
        conn.execute(text("CREATE TABLE test_runs (submission_id INTEGER)"))
        conn.execute(text("CREATE TABLE analyses (submission_id INTEGER)"))
        with mock.patch.object(
            models, "lock_timeout", wraps=models.lock_timeout
        ) as timeout:
            models.sync_schema(conn)
            models.sync_schema(conn)  # idempotent
            conn.execute(text("SELECT style, style_features FROM analyses"))
        db = inspect(conn)
        assert "example_checks" in db.get_table_names()
        assert {"draft", "draft_note"} <= {c["name"] for c in db.get_columns("tasks")}
        assert {"reference_output", "ref_checked"} <= {
            c["name"] for c in db.get_columns("test_cases")
        }
        assert "output" in {c["name"] for c in db.get_columns("test_runs")}
        indexes = [i["name"] for i in db.get_indexes("generation_jobs")]
    assert indexes == ["generation_jobs_one_running"]
    assert timeout.call_count >= 2  # before the first ALTER of each sync


def test_schema_sync_waits_for_the_other_process_on_postgres() -> None:
    """App and worker start together: the second waits instead of creating the
    same table twice, and gives up after the lock timeout."""
    from app import models

    conn = mock.MagicMock()
    conn.dialect.name = "postgresql"
    with (
        mock.patch.object(models.Base.metadata, "create_all"),
        mock.patch.object(models, "sync_lang_check"),
        mock.patch.object(models, "sync_new_columns"),
        mock.patch.object(models, "sync_draft_columns"),
        mock.patch.object(models.GenerationJob.__table__, "indexes", set()),
    ):
        models.sync_schema(conn)
    sql = [str(c.args[0]) for c in conn.execute.call_args_list]
    assert sql == [
        "SET LOCAL lock_timeout = '5s'",
        "SELECT pg_advisory_xact_lock(:key)",
    ]
