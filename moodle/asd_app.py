"""App side of the ASD-3 demo course: practices, tasks, tests and a few judged works.

Runs inside the app container next to `asd_tasks.py`, with the JSON printed by
`asd_course.php` (moodle/asd_seed.sh does all of it). Practices are bound to the Moodle
LTI activities the way a launch binds them (resource link id = LTI instance id), so the
first launch finds them ready. Expected outputs come from the Python reference run in
the sandbox (`fill_expected`). Works are queued as a batch run for the worker and their
grades are published to the Moodle gradebook. Safe to run again: only what is missing
or changed is written.

    PYTHONPATH=/app/backend:/tmp/asd python -m asd_app /tmp/asd/moodle.json
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.db import SessionLocal
from app.judging.grade import primary_group_id, snapshot_for_publish
from app.judging.judge import invalidate_task_runs
from app.judging.testgen import fill_expected
from app.lti.ags import access_token, publish_score
from app.models import (
    BatchRun,
    Course,
    Grade,
    Practice,
    Submission,
    Task,
    TestCase,
    User,
)
from app.moodle_ws import sync_groups
from app.queue import schedule_batch
from app.sandbox import get_sandbox
from asd_tasks import WORKS, tasks
from sqlalchemy import select
from sqlalchemy.orm import Session

BATCH_WAIT_S = 600


def ensure_task(
    session: Session, practice: Practice, position: int, spec: dict[str, Any]
) -> Task:
    task = session.scalars(
        select(Task).where(Task.practice_id == practice.id, Task.position == position)
    ).first() or Task(practice_id=practice.id, position=position)
    task.title = spec["title"]
    task.statement_md = spec["statement"]
    task.examples = [{"input": i, "output": o} for i, o in spec["examples"]]
    task.time_limit_ms = spec["time_ms"]
    task.memory_mb = spec["memory_mb"]
    task.max_score = spec["max_score"]
    task.starred = spec["starred"]
    task.languages = ["python", "cpp"]
    task.reference_lang, task.reference_source = "python", spec["python"]
    session.add(task)
    session.flush()
    return task


async def ensure_tests(session: Session, task: Task, spec: dict[str, Any]) -> None:
    wanted = [
        ("example", f"Пример {i}", i_o[0]) for i, i_o in enumerate(spec["examples"], 1)
    ]
    wanted += spec["tests"]
    have = [(t.kind, t.label, t.input) for t in task.tests]
    if have == wanted and all(t.valid for t in task.tests):
        return
    outs = [o for _, o in spec["examples"]] + [""] * len(spec["tests"])
    rows = [
        TestCase(position=i, kind=kind, label=label, input=inp, expected=out)
        for i, ((kind, label, inp), out) in enumerate(zip(wanted, outs, strict=True), 1)
    ]
    await fill_expected(get_sandbox(get_settings()), task, rows)
    bad = [f"{t.label}: {t.invalid_reason}" for t in rows if not t.valid]
    if bad:
        raise SystemExit(f"{task.title}: reference failed {bad}")
    invalidate_task_runs(session, task.id)
    for old in list(task.tests):
        session.delete(old)
    session.flush()
    for t in rows:
        t.task_id = task.id
    session.add_all(rows)
    session.flush()
    session.expire(task, ["tests"])
    print(f"  tests: {task.title} — {len(rows)}")


async def main(path: str) -> None:
    moodle = json.loads(Path(path).read_text(encoding="utf-8"))
    with SessionLocal() as session:
        context_id = str(moodle["course_id"])
        course = session.scalars(
            select(Course).where(Course.lti_context_id == context_id)
        ).first()
        course = course or Course(lti_context_id=context_id)
        course.title = moodle["course_title"]
        session.add(course)
        session.commit()
        print(f"groups synced: {await sync_groups(session, course)}")

        practices: dict[str, Practice] = {}
        for key, item in moodle["practices"].items():
            link = str(item["instance"])
            practice = session.scalars(
                select(Practice).where(Practice.lti_resource_link_id == link)
            ).first() or Practice(lti_resource_link_id=link, course=course)
            practice.title = item["name"]
            practice.lineitem_url = practice.lineitem_url or item["lineitem"]
            session.add(practice)
            session.flush()
            practices[key] = practice
            print(f"practice {practice.id}: {practice.title} (link {link})")
            for position, spec in enumerate(tasks(key), 1):
                await ensure_tests(
                    session, ensure_task(session, practice, position, spec), spec
                )
            session.commit()

        session.expire_all()  # practice.tasks may be cached from before the tasks
        # works: users come from the group sync; Moodle sends the user id as LTI sub
        users: dict[str, User] = {}
        for login, moodle_id in moodle["users"].items():
            user = session.scalars(
                select(User).where(User.moodle_user_id == moodle_id)
            ).first()
            if user is None:
                raise SystemExit(f"{login} is not in a synced group")
            user.lti_sub = user.lti_sub or str(moodle_id)
            users[login] = user
        to_run: set[tuple[int, int]] = set()
        now = datetime.now(UTC)
        for login, key, number, lang, source, days in WORKS:
            practice, user = practices[key], users[login]
            task = practice.tasks[number - 1]
            exists = session.scalars(
                select(Submission.id).where(
                    Submission.user_id == user.id,
                    Submission.task_id == task.id,
                    Submission.source == source,
                )
            ).first()
            if exists:
                continue
            ext = "py" if lang == "python" else "cpp"
            session.add(
                Submission(
                    user_id=user.id,
                    task_id=task.id,
                    lang=lang,
                    source=source,
                    filename=f"solution.{ext}",
                    created_at=now - timedelta(days=days, hours=number),
                )
            )
            to_run.add((practice.id, primary_group_id(session, user.id, course.id)))
        batches = [schedule_batch(session, p, g, None) for p, g in sorted(to_run)]
        session.commit()
        print(f"works queued: {len(batches)} batch runs")

        deadline = time.monotonic() + BATCH_WAIT_S
        ids = [b.id for b in batches]
        while ids and time.monotonic() < deadline:
            session.expire_all()
            states = [session.get_one(BatchRun, i).status for i in ids]
            if all(s in ("done", "failed") for s in states):
                break
            await asyncio.sleep(5)
        for i in ids:
            b = session.get_one(BatchRun, i)
            print(f"batch {b.id}: {b.status} {b.error or ''}")

        # publish to the Moodle gradebook what is judged and not yet published
        grades = session.scalars(
            select(Grade).where(
                Grade.practice_id.in_([p.id for p in practices.values()]),
                Grade.prelim_score.is_not(None),
                Grade.published_at.is_(None),
            )
        ).all()
        if grades:
            token = access_token()
            for grade in grades:
                practice = grade.practice
                max_score = sum(t.max_score for t in practice.tasks)
                publish_score(
                    practice,
                    grade.user,
                    grade.prelim_score,
                    max_score,
                    grade.prelim_comment or "",
                    token=token,
                )
                snapshot_for_publish(session, grade)
                session.commit()
                print(
                    f"published: {grade.user.name}, {practice.title}: "
                    f"{grade.prelim_score}"
                )


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
