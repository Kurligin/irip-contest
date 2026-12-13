"""Judge every work of every practice again, whatever the tests said before.

The results of the tests are dropped the way an edit of the tests drops them, then every
group that has works gets an ordinary run, the practices with the older works first: the
threshold of a student's hand comes from the works of the other practices. Scores and
comments given by hand, grades locked in person and the Moodle gradebook stay as they
are. Needs the worker; from the root of the repository:

    docker compose exec -T -e PYTHONPATH=/app/backend app \\
        python - < moodle/rejudge_all.py
"""

from __future__ import annotations

import time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.judging.grade import primary_groups
from app.judging.judge import invalidate_task_runs
from app.models import BatchRun, Grade, Practice, Submission, Task, User
from app.queue import schedule_batch

WAIT_S = 3600


def practices_by_age(session: Session) -> list[Practice]:
    return list(
        session.scalars(
            select(Practice)
            .join(Task)
            .join(Submission)
            .where(Task.draft.is_(False))
            .group_by(Practice.id)
            .order_by(func.min(Submission.created_at))
        )
    )


def scores(session: Session) -> dict[tuple[int, int], float | None]:
    rows = session.execute(select(Grade.practice_id, Grade.user_id, Grade.prelim_score))
    return {(practice, user): score for practice, user, score in rows}


def requeue(session: Session, practice: Practice) -> list[int]:
    """Drop the results of a practice and queue its groups; not committed."""
    task_ids = [task.id for task in practice.live_tasks]
    for task_id in task_ids:
        invalidate_task_runs(session, task_id)
    primary = primary_groups(practice.course_id)
    groups = session.scalars(
        select(primary.c.group_id)
        .join(Submission, Submission.user_id == primary.c.user_id)
        .where(Submission.task_id.in_(task_ids))
        .distinct()
        .order_by(primary.c.group_id)
    ).all()
    return [schedule_batch(session, practice.id, g, None).id for g in groups]


def wait(session: Session, ids: list[int]) -> None:
    deadline = time.monotonic() + WAIT_S
    while time.monotonic() < deadline:
        session.expire_all()
        runs = [session.get_one(BatchRun, i) for i in ids]
        if all(run.status in ("done", "failed") for run in runs):
            break
        time.sleep(5)
    for run in runs:
        if run.status != "done" or run.error:
            print(f"run {run.id}: {run.status} {run.error or ''}")


def main() -> None:
    with SessionLocal() as session:
        # a run that is already going would judge the works by the results dropped here
        if session.scalar(select(BatchRun.id).where(BatchRun.status == "running")):
            raise SystemExit("a run is going now: start again when it is over")
        before = scores(session)
        practices = practices_by_age(session)
        ids = [i for practice in practices for i in requeue(session, practice)]
        session.commit()
        print(f"{len(ids)} runs queued")
        wait(session, ids)

        session.expire_all()
        after = scores(session)
        names = {u.id: u.name for u in session.scalars(select(User))}
        for practice in practices:
            print(f"\n{practice.title}: preliminary score before -> after")
            rows = [(names[u], u) for p, u in after if p == practice.id]
            for name, user in sorted(rows):
                old, new = before.get((practice.id, user)), after[practice.id, user]
                if old is None and new is None:
                    continue
                mark = "" if old == new else "  changed"
                print(f"  {name}: {old} -> {new}{mark}")


if __name__ == "__main__":
    main()
