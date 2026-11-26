from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Course,
    Grade,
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
