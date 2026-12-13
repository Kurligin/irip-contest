"""A past for the students of the ASD-3 demo course: their hand, the first of two
similar works, the tests most of a group failed.

Everybody's works of «Контрольная работа №1» are dated a month before «Обходы графа»;
then come a few new works in «Обходы графа», for tasks their authors had not handed in.
Data: asd_past_works.py. The exam is run first: the threshold of the student's hand is
taken from the analysed works of the other practices. Run by moodle/asd_past.sh inside
the app container. Nothing else is written: no settings, no grades by hand, nothing to
the Moodle gradebook. Safe to run again: a work already there is skipped.

    PYTHONPATH=/app/backend:/tmp/asd \\
        python /tmp/asd/asd_past.py /tmp/asd/asd_moodle.json
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from asd_app import ensure_task, ensure_tests
from asd_full import Stand, batch
from asd_past_works import EXAM, EXAM_TITLES, TRAVERSALS
from asd_tasks import tasks
from sqlalchemy import func, select

from app.db import SessionLocal
from app.judging.grade import primary_group_id
from app.models import GroupSettings, Practice, Submission, Task

BESIDE = "--beside"  # add the exam's missing tasks next to the ones of the teacher


async def exam_tasks(stand: Stand, practice: Practice, beside: bool) -> list[Task]:
    """The four tasks the works are for; the ones a stand seeded earlier lacks are
    added after all others. A task found by its title is left as it is."""
    session = stand.session
    have = {t.title: t for t in practice.live_tasks}
    missing = [s for s in tasks("kr1") if s["title"] not in have]
    others = [title for title in have if title not in EXAM_TITLES]
    if missing and others and not beside:
        raise SystemExit(
            f"«{practice.title}» has tasks of its own: {', '.join(others)}.\n"
            f"To add {', '.join(s['title'] for s in missing)} beside them: {BESIDE}"
        )
    for spec in missing:
        position = max((t.position for t in practice.tasks), default=0) + 1
        task = ensure_task(session, practice, position, spec)
        await ensure_tests(session, task, spec)
        session.expire(practice, ["tasks", "live_tasks"])
        have[task.title] = task
    return [have[title] for title in EXAM_TITLES]


def add_work(
    stand: Stand, login: str, task: Task, lang: str, source: str, at: datetime
) -> bool:
    user = stand.users[login]
    sent = select(Submission.id).where(
        Submission.user_id == user.id,
        Submission.task_id == task.id,
        Submission.source == source,
    )
    if stand.session.scalars(sent).first():
        return False
    stand.session.add(
        Submission(
            user_id=user.id,
            task_id=task.id,
            lang=lang,
            source=source,
            filename="solution.cpp" if lang == "cpp" else "solution.py",
            created_at=at,
        )
    )
    stand.session.flush()
    return True


def add_traversals(stand: Stand) -> None:
    """The new works of «Обходы графа», all before the deadlines of their groups."""
    session = stand.session
    ours = {source for _, _, _, source, _, _ in TRAVERSALS}
    last = datetime.now(UTC)
    for login in {work[0] for work in TRAVERSALS}:
        group = primary_group_id(session, stand.users[login].id, stand.bfs.course_id)
        gs = session.get(GroupSettings, (stand.bfs.id, group))
        if gs is not None and gs.deadline is not None:
            last = min(last, gs.deadline)
    first = last - timedelta(hours=1 + max(work[-1] for work in TRAVERSALS))
    for login, number, lang, source, what, hours in TRAVERSALS:
        task = stand.task(number)
        sent = session.scalars(
            select(Submission.source).where(
                Submission.user_id == stand.users[login].id,
                Submission.task_id == task.id,
            )
        ).all()
        if set(sent) - ours:
            print(f"  {login} task {number}: has a work of his own, left alone")
            continue
        at = first + timedelta(hours=hours)
        new = add_work(stand, login, task, lang, source, at)
        print(f"  {login} task {number}: {'added' if new else 'was there'} — {what}")


def add_exam(stand: Stand, exam: list[Task]) -> None:
    """One class of two hours, thirty days before the first work of «Обходы графа»."""
    earliest = stand.session.scalar(
        select(func.min(Submission.created_at))
        .join(Task)
        .where(Task.practice_id == stand.bfs.id)
    )
    start = (earliest - timedelta(days=30)).replace(hour=7, minute=40, second=0)
    added = 0
    for i, (login, lang, sources, _) in enumerate(EXAM):
        for number, (task, source) in enumerate(zip(exam, sources, strict=True), 1):
            at = start + timedelta(minutes=22 * number, seconds=97 * (i * 5 % 12))
            added += add_work(stand, login, task, lang, source, at)
    print(f"exam works on {start:%d.%m.%Y}: {added} added")


def main(path: str, beside: bool) -> None:
    moodle: dict[str, Any] = json.loads(Path(path).read_text(encoding="utf-8"))
    with SessionLocal() as session:
        stand = Stand(session, moodle)
        link = str(moodle["practices"]["kr1"]["instance"])
        practice = session.scalars(
            select(Practice).where(Practice.lti_resource_link_id == link)
        ).one()
        # one loop for all the tasks: the sandbox client is bound to it
        exam = asyncio.run(exam_tasks(stand, practice, beside))
        add_traversals(stand)
        add_exam(stand, exam)
        session.commit()
        batch(stand, practice)
        batch(stand, stand.bfs)


if __name__ == "__main__":
    main(sys.argv[1], BESIDE in sys.argv[2:])
