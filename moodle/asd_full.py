"""Every result the service has, on the ASD-3 demo course.

Practice «Обходы графа (BFS/DFS)», on top of what moodle/asd_seed.sh made. Works go
through the same functions the API calls (student.submit, teacher.put_tests,
put_grade, publish); the worker judges them in the sandbox and analyses them. Run by
moodle/asd_full.sh phase by phase, inside the app container:

    PYTHONPATH=/app/backend:/tmp/asd \
        python /tmp/asd/asd_full.py <phase> /tmp/asd/asd_moodle.json

Phases: setup, submit, submit-down (the sandbox stopped meanwhile), teacher; before
the last one asd_past.sh gives the students a past and runs the batches. Safe to run
again: what is there already is skipped, the works sent after the publication wait for
a run again.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from asd_full_works import (
    WORK_SANDBOX_DOWN,
    WORKS,
    WORKS_AFTER_PUBLISH,
    only_examples,
)
from fastapi import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.constructs import CATALOG
from app.api import student, teacher
from app.config import get_settings
from app.db import SessionLocal
from app.models import (
    BatchRun,
    ExampleCheck,
    Grade,
    Group,
    GroupSettings,
    Practice,
    Submission,
    Task,
    User,
)
from app.queue import schedule_batch
from app.sandbox import get_sandbox

DRAFT_TITLE = "Двудольный граф (BFS)"
OWN_TEST_LABEL = "мой: два куска графа"
WAIT_S = 900


class Stand:
    def __init__(self, session: Session, moodle: dict[str, Any]) -> None:
        self.session = session
        link = str(moodle["practices"]["bfs"]["instance"])
        self.bfs = session.scalars(
            select(Practice).where(Practice.lti_resource_link_id == link)
        ).one()
        self.users = {
            login: session.scalars(
                select(User).where(User.moodle_user_id == moodle_id)
            ).one()
            for login, moodle_id in moodle["users"].items()
        }
        self.groups = {
            g.name: g
            for g in session.scalars(
                select(Group).where(Group.course_id == self.bfs.course_id)
            )
        }

    def task(self, number: int) -> Task:
        return self.bfs.live_tasks[number - 1]


def setup(stand: Stand) -> None:
    session, bfs = stand.session, stand.bfs
    now = datetime.now(UTC)
    # group 2 is past its deadline: what it sends now is late; group 3 is checked
    # strictly: formatting counts there
    plan = {
        "УИБО-01-25": (now + timedelta(days=5), "normal"),
        "УИБО-02-25": (now - timedelta(days=2), "normal"),
        "УИБО-03-25": (now + timedelta(days=5), "strict"),
    }
    for name, (deadline, strictness) in plan.items():
        group = stand.groups[name]
        gs = session.get(GroupSettings, (bfs.id, group.id)) or GroupSettings(
            practice_id=bfs.id, group_id=group.id
        )
        if gs.deadline is None:  # once: a rerun keeps the same deadline
            gs.deadline = deadline
        gs.strictness = strictness
        session.add(gs)
        print(f"group {name}: deadline {gs.deadline:%d.%m %H:%M}, {strictness}")
        if (gs.deadline < now) != (deadline < now):
            print(
                "  ! the deadline was set before: late works will not show as planned"
            )
    # task 3: recursion is forbidden (the statement asks for a loop), classes not
    # taught yet
    cycle = stand.task(3)
    cycle.rules = {
        "forbidden": ["recursion"],
        "passed_topics": sorted(set(CATALOG) - {"class", "goto"}),
        "required_method": None,
        "forbidden_libs": [],
    }
    session.commit()
    print("task 3 rules: no recursion, classes not taught yet")

    sandbox = get_sandbox(get_settings())
    draft = next((t for t in bfs.tasks if t.title == DRAFT_TITLE), None)
    if draft is None:
        body = teacher.TaskIn(
            title=DRAFT_TITLE,
            statement_md="Проверьте, можно ли раскрасить вершины графа в два цвета так,"
            " чтобы концы каждого ребра были разного цвета.",
            max_score=10,
            languages=["python", "cpp"],
        )
        out = teacher.create_task(bfs, body, sandbox, session)
        draft = session.get_one(Task, out.id)
    # TaskIn has no draft: drafts come from the generation by course materials
    # (api/materials.py), which sets these two the same way
    draft.draft = True
    draft.draft_note = "Не опубликована: дописать тесты и эталонное решение"
    session.commit()
    session.expire(bfs, ["tasks", "live_tasks"])
    print(f"draft task {draft.id}: {DRAFT_TITLE}")

    distance = stand.task(2)
    if not any(t.label == OWN_TEST_LABEL for t in distance.tests):
        body = [
            teacher.TestIn(id=t.id, label=t.label, kind=t.kind) for t in distance.tests
        ] + [
            # the teacher's answer is wrong: t is out of reach, the reference says -1
            teacher.TestIn(
                label=OWN_TEST_LABEL,
                kind="custom",
                input="4 2 1 4\n1 2\n3 4\n",
                expected="2\n",
            )
        ]
        tests = asyncio.run(teacher.put_tests(distance, body, sandbox, session))
        mine = tests[-1]
        print(
            f"own test of task 2: valid={mine.valid}, reference says"
            f" {mine.reference_output!r}, {mine.invalid_reason}"
        )


def _submit(
    stand: Stand, works: list[tuple[str, int, str, str, str]], waiting: bool = False
) -> list[int]:
    """waiting: the work is to stay unjudged: sent again once a run judged it."""
    session = stand.session
    sandbox = get_sandbox(get_settings())
    ids = []
    for login, number, lang, source, what in works:
        user, task = stand.users[login], stand.task(number)
        query = select(Submission.id).where(
            Submission.user_id == user.id,
            Submission.task_id == task.id,
            Submission.source == source,
        )
        if waiting:
            query = query.where(Submission.status == "uploaded")
        sent = session.scalars(query).first()
        if sent:
            print(f"  {login} task {number}: sent before ({sent})")
            continue
        name = "solution.cpp" if lang == "cpp" else "solution.py"
        upload = student.Upload(lang, source, name)
        out = student.submit(task.id, user, upload, session, sandbox, Response())
        sub = session.get(Submission, out.id)
        late = " late" if sub is not None and sub.late else ""
        print(f"  {login} task {number}: submission {out.id}{late} — {what}")
        ids.append(out.id)
    return ids


def _wait_checks(session: Session, ids: list[int]) -> None:
    deadline = time.monotonic() + 180
    while ids and time.monotonic() < deadline:
        session.expire_all()
        checks = [session.get(ExampleCheck, i) for i in ids]
        if all(c is None or c.status in ("done", "cancelled") for c in checks):
            break
        time.sleep(2)
    for i in ids:
        c = session.get(ExampleCheck, i)
        state = "no check" if c is None else f"{c.status} {c.outcome or ''}"
        extra = f" (example {c.failed_example})" if c and c.failed_example else ""
        print(f"  examples of {i}: {state}{extra}")


def submit(stand: Stand) -> None:
    examples = [t for t in stand.task(1).tests if t.kind == "example"]
    hardcoded = only_examples(
        [t.input for t in examples], [t.expected for t in examples]
    )
    works = [
        *WORKS,
        ("asd04", 1, "python", hardcoded, "только примеры: ответы вписаны"),
    ]
    _wait_checks(stand.session, _submit(stand, works))


def submit_down(stand: Stand) -> None:
    _wait_checks(stand.session, _submit(stand, [WORK_SANDBOX_DOWN]))


def batch(stand: Stand, practice: Practice) -> None:
    """Run every group of the practice and wait; asd_past.py calls it."""
    session = stand.session
    runs = [
        schedule_batch(session, practice.id, g.id, None) for g in stand.groups.values()
    ]
    session.commit()
    ids = [r.id for r in runs]
    print(f"{practice.title}: batch runs queued: {ids}")
    deadline = time.monotonic() + WAIT_S
    while time.monotonic() < deadline:
        session.expire_all()
        states = [session.get_one(BatchRun, i).status for i in ids]
        if all(s in ("done", "failed") for s in states):
            break
        time.sleep(5)
    for i in ids:
        run = session.get_one(BatchRun, i)
        print(f"  batch {run.id}: {run.status} {run.error or ''}")


def _grade(stand: Stand, login: str, **fields: Any) -> None:
    user = stand.users[login]
    out = teacher.put_grade(
        user.id, stand.bfs, teacher.GradeIn(**fields), stand.session
    )
    print(
        f"  {login}: final {out.final_score}, manual {out.manual_task_scores},"
        f" in person {out.locked_in_person}"
    )


def teacher_side(stand: Stand) -> None:
    session = stand.session
    t1 = stand.task(1)
    print("grades:")
    _grade(
        stand,
        "asd04",
        task_scores={t1.id: 0},
        final_comment="Ответы подогнаны под примеры из условия: задача 1 не засчитана.",
    )
    _grade(stand, "asd01", final_comment="Всё решено, хорошая работа.")
    _grade(
        stand,
        "asd08",
        task_scores={t1.id: 8},
        final_comment="Матрица смежности не влезает в память на больших тестах,"
        " но обход верный: 8 из 10 за задачу 1.",
    )
    prelim = session.scalars(
        select(Grade.prelim_score).where(
            Grade.user_id == stand.users["asd06"].id, Grade.practice_id == stand.bfs.id
        )
    ).first()
    top = sum(t.max_score for t in stand.bfs.live_tasks)
    _grade(
        stand,
        "asd06",
        final_score=min(top, (prelim or 0) + 2),
        final_comment="+2 балла за разбор решения на семинаре.",
    )
    _grade(
        stand,
        "asd10",
        final_score=24,
        locked_in_person=True,
        final_comment="Защитил решения очно на семинаре.",
    )
    group = stand.groups["УИБО-01-25"]
    out = teacher.publish(stand.bfs, group, session)
    print(f"published {group.name}: {out}")
    print("after publication:")
    _wait_checks(session, _submit(stand, WORKS_AFTER_PUBLISH, waiting=True))


PHASES = {
    "setup": setup,
    "submit": submit,
    "submit-down": submit_down,
    "teacher": teacher_side,
}


def main(phase: str, path: str) -> None:
    moodle = json.loads(Path(path).read_text(encoding="utf-8"))
    with SessionLocal() as session:
        PHASES[phase](Stand(session, moodle))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
