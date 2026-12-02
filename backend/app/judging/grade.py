from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import Subquery, func, select
from sqlalchemy.orm import Session

from app.judging.compare import Verdict
from app.models import Grade, Group, GroupSettings, Membership, Submission

# fewer hidden tests than this say too little to mark "passes only the examples"
ONLY_EXAMPLES_MIN_HIDDEN = 3


def task_score(verdicts: list[Verdict], max_score: float, scoring: str) -> float | None:
    """Preliminary score: share of passed tests, or all-or-nothing.

    None means the score cannot be trusted (no valid tests or a sandbox
    failure): the caller marks the submission status="error".
    """
    if not verdicts or "IE" in verdicts:
        return None
    passed = verdicts.count("OK")
    if scoring == "all_or_nothing":
        return round(max_score, 2) if passed == len(verdicts) else 0.0
    return round(max_score * passed / len(verdicts), 2)


def only_examples(results: Sequence[tuple[str, str]]) -> bool:
    """(test kind, verdict) of the valid tests: every example of the statement passed
    and every hidden test, at least ONLY_EXAMPLES_MIN_HIDDEN of them, gave a wrong
    answer. That is what printing the expected answers gives; a slow solution
    (TLE), a crash (RE) or a sandbox failure (IE) is something else."""
    examples = [verdict for kind, verdict in results if kind == "example"]
    hidden = [verdict for kind, verdict in results if kind != "example"]
    return (
        bool(examples)
        and all(v == "OK" for v in examples)
        and len(hidden) >= ONLY_EXAMPLES_MIN_HIDDEN
        and all(v == "WA" for v in hidden)
    )


def pick_counted(
    subs: list[Submission], deadline: datetime | None
) -> tuple[Submission | None, bool]:
    """Last submission before the deadline (else the last late one) and a late flag.

    Without a deadline the last submission counts and nothing is late.
    """
    ordered = sorted(subs, key=lambda s: (s.created_at, s.id))
    if deadline is None:
        return (ordered[-1] if ordered else None), False
    on_time = [s for s in ordered if s.created_at <= deadline]
    has_late = len(on_time) < len(ordered)
    if on_time:
        return on_time[-1], has_late
    return (ordered[-1] if ordered else None), has_late


def primary_groups(course_id: int) -> Subquery:
    """(user_id, group_id): a student in several groups of a course belongs to
    the smallest group id. The one rule for runs, reports, publication and the
    student API."""
    return (
        select(Membership.user_id, func.min(Membership.group_id).label("group_id"))
        .join(Group, Group.id == Membership.group_id)
        .where(Group.course_id == course_id)
        .group_by(Membership.user_id)
        .subquery()
    )


def primary_group_id(session: Session, user_id: int, course_id: int) -> int | None:
    primary = primary_groups(course_id)
    return session.scalar(
        select(primary.c.group_id).where(primary.c.user_id == user_id)
    )


def effective_task_score(grade: Grade, task_id: int) -> float | None:
    """The teacher's score of the task, else the run's."""
    key = str(task_id)
    manual = grade.manual_task_scores or {}
    return manual[key] if key in manual else (grade.task_scores or {}).get(key)


def snapshot_for_publish(session: Session, grade: Grade) -> None:
    """Freeze what the student sees: the score, the comment, task scores and
    verdicts of counted submissions. Later reruns and drafts do not leak."""
    practice = grade.practice
    group_id = primary_group_id(session, grade.user_id, practice.course_id)
    gs = session.get(GroupSettings, (practice.id, group_id)) if group_id else None
    deadline = gs.deadline if gs else None
    details = {}
    for task in practice.live_tasks:
        subs = list(
            session.scalars(
                select(Submission).where(
                    Submission.user_id == grade.user_id, Submission.task_id == task.id
                )
            )
        )
        sub, _ = pick_counted(subs, deadline)
        runs = sorted(sub.runs, key=lambda r: r.test.position) if sub else []
        details[str(task.id)] = {
            "score": effective_task_score(grade, task.id),
            "submission_id": sub.id if sub else None,
            "verdicts": [r.verdict for r in runs],
        }
    grade.published_score = (
        grade.final_score if grade.final_score is not None else grade.prelim_score
    )
    grade.published_comment = (
        grade.final_comment if grade.final_comment is not None else grade.prelim_comment
    )
    grade.published_details = details
    grade.published_at = datetime.now(UTC)
