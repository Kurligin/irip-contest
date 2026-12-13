"""The demo course (moodle/asd_past.py, rejudge_all.py) shows what it was made for: one
student writes in another hand, the author of a copied work stays the first."""

import asyncio
import json
import sys
import time
from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analysis.analyze import Analyzer
from app.models import (
    Analysis,
    BatchRun,
    Course,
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
from app.queue import run_once
from app.sandbox.base import Limits, RunResult

sys.path.append(str(Path(__file__).parents[2] / "moodle"))

import asd_past  # noqa: E402
import asd_tasks  # noqa: E402
import rejudge_all  # noqa: E402
from asd_app import ensure_task  # noqa: E402
from asd_full_works import (  # noqa: E402
    WORK_SANDBOX_DOWN,
    WORKS,
    WORKS_AFTER_PUBLISH,
    only_examples,
)

LOGINS = [f"asd{i:02}" for i in range(1, 13)]


class AnswersNothing:
    """Every program ends well and prints nothing: the analysis reads the code only."""

    name = "nothing"

    async def run_many(
        self, lang: str, source: str, stdins: list[str], limits: Limits
    ) -> list[RunResult]:
        return [RunResult("ok", "", "", "", 1, 1, 1) for _ in stdins]


def course(session: Session) -> dict[str, Any]:
    """Groups and practices as on a stand seeded before the exam got tasks 3 and 4;
    returns what asd_course.php prints."""
    moodle: dict[str, Any] = {"course_id": 1, "practices": {}, "users": {}}
    c = Course(id=1, lti_context_id="1")
    session.add(c)
    for n in range(3):
        session.add(Group(id=n + 1, course=c, name=f"УИБО-0{n + 1}-25"))
    for i, login in enumerate(LOGINS):
        session.add(User(id=i + 1, moodle_user_id=100 + i, name=login))
        session.flush()
        session.add(Membership(user_id=i + 1, group_id=i // 4 + 1))
        moodle["users"][login] = 100 + i
    for n, key in enumerate(("kr1", "bfs", "dijkstra", "mst"), 1):
        practice = Practice(id=n, course=c, lti_resource_link_id=str(n), title=key)
        session.add(practice)
        session.flush()
        for position, spec in enumerate(asd_tasks.tasks(key)[:3], 1):
            if key != "kr1" or position < 3:
                ensure_task(session, practice, position, spec)
        moodle["practices"][key] = {"instance": n}
    session.commit()
    return moodle


def add_tests(session: Session, task: Task) -> None:
    for i, ex in enumerate(task.examples, 1):
        row = TestCase(position=i, kind="example", label=f"Пример {i}", **_io(ex))
        row.task_id = task.id
        session.add(row)
    session.flush()


def _io(example: dict[str, str]) -> dict[str, str]:
    return {"input": example["input"], "expected": example["output"]}


def earlier_works(session: Session) -> None:
    """What asd_seed.sh and asd_full.sh send."""
    now = datetime.now(UTC)
    tasks = {
        (t.practice.title, t.position): t for t in session.scalars(select(Task)).all()
    }
    first = tasks["bfs", 1].examples
    hardcoded = only_examples([e["input"] for e in first], [e["output"] for e in first])
    late = [
        *WORKS,
        ("asd04", 1, "python", hardcoded, ""),
        WORK_SANDBOX_DOWN,
        *WORKS_AFTER_PUBLISH,
    ]
    rows = [(w[0], w[1], *w[2:5], now - timedelta(days=w[5])) for w in asd_tasks.WORKS]
    rows += [
        (w[0], "bfs", *w[1:4], now + timedelta(seconds=i)) for i, w in enumerate(late)
    ]
    for login, key, number, lang, source, at in rows:
        session.add(
            Submission(
                user_id=LOGINS.index(login) + 1,
                task_id=tasks[key, number].id,
                lang=lang,
                source=source,
                created_at=at,
            )
        )
    for group, days in ((1, 5), (2, -2), (3, 5)):
        session.add(
            GroupSettings(
                practice_id=2, group_id=group, deadline=now + timedelta(days=days)
            )
        )
    session.commit()


def worker(session: Session, sandbox: Any) -> Callable[[float], None]:
    """Stands in for time.sleep of the scripts: the worker takes a run meanwhile."""
    analyze = Analyzer()
    return lambda _: asyncio.run(run_once(session, sandbox, analyze)) and None


@pytest.fixture
def stand(session: Session, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    async def tests_of(session: Session, task: Task, spec: dict[str, Any]) -> None:
        add_tests(session, task)

    moodle = course(session)
    for task in session.scalars(select(Task)).all():
        add_tests(session, task)
    earlier_works(session)
    monkeypatch.setattr(asd_past, "ensure_tests", tests_of)
    for module in (asd_past, rejudge_all):
        monkeypatch.setattr(module, "SessionLocal", lambda: nullcontext(session))
    monkeypatch.setattr(time, "sleep", worker(session, AnswersNothing()))
    return moodle


def test_a_past_for_the_demo_students(
    session: Session, stand: dict[str, Any], tmp_path: Path
) -> None:
    path = tmp_path / "moodle.json"
    path.write_text(json.dumps(stand))
    count = select(func.count()).select_from(Submission)
    before = session.scalar(count)
    asd_past.main(str(path), beside=False)
    assert session.scalar(count) == before + 48 + 4
    asd_past.main(str(path), beside=False)
    assert session.scalar(count) == before + 48 + 4
    assert {r.status for r in session.scalars(select(BatchRun))} == {"done"}

    works = session.execute(
        select(User.name, Submission, Analysis)
        .join(Submission, Submission.user_id == User.id)
        .join(Analysis)
        .join(Task)
        .where(Task.practice_id == 2)
    ).all()
    changed = {
        name: a.style["reasons"]
        for name, _, a in works
        if a.style and a.style["state"] == "changed"
    }
    assert "asd12" in changed and len(changed) <= 2
    assert 2 <= len(changed["asd12"]) <= 4

    def peers(name: str) -> list[tuple[str, bool]]:
        mine = [(s.id, a) for n, s, a in works if n == name and s.task.position == 2]
        return [(e["name"], e["earlier"]) for e in max(mine)[1].similar_to]

    assert peers("asd05") == [("asd09", True)]
    assert peers("asd09") == [("asd05", False)]


def test_the_exam_with_other_tasks_is_not_touched(
    session: Session, stand: dict[str, Any], tmp_path: Path
) -> None:
    path = tmp_path / "moodle.json"
    path.write_text(json.dumps(stand))
    session.add(Task(practice_id=1, position=3, title="Своя задача", max_score=10))
    session.commit()
    with pytest.raises(SystemExit, match="Своя задача"):
        asd_past.main(str(path), beside=False)
    session.rollback()
    count = (
        select(func.count()).select_from(Submission).join(Task).filter_by(practice_id=1)
    )
    assert session.scalar(count) == 0
    asd_past.main(str(path), beside=True)
    assert session.scalar(count) == 48
    own = select(Task.title).filter_by(practice_id=1, position=3)
    assert session.scalars(own).all() == ["Своя задача"]


def test_rejudge_all_keeps_what_the_teacher_typed(
    session: Session, stand: dict[str, Any], capsys: pytest.CaptureFixture[str]
) -> None:
    typed = {"manual_task_scores": {"3": 8.0}, "final_score": 8, "final_comment": "ок"}
    grade = Grade(user_id=8, practice_id=2, task_scores={}, prelim_score=1, **typed)
    locked = Grade(user_id=10, practice_id=2, final_score=24, locked_in_person=True)
    session.add_all([grade, locked])
    session.commit()
    rejudge_all.main()
    runs = session.scalars(select(BatchRun).order_by(BatchRun.id)).all()
    # dijkstra has works of groups 1 and 2 only; nobody sent anything to the rest
    assert [(r.practice_id, r.group_id) for r in runs] == [
        *((2, g) for g in (1, 2, 3)),
        *((3, g) for g in (1, 2)),
    ]
    assert {key: getattr(grade, key) for key in typed} == typed
    assert (locked.final_score, locked.prelim_score) == (24, None)
    assert "asd08: 1.0 -> 0.0  changed" in capsys.readouterr().out
