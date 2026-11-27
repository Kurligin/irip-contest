"""Analysis of one checked work for the teacher's report: broken rules, similar works of
other students of the practice and the suspicion of a neural network.

The worker calls it after judging (`analyze` of `process_batch`); the result is advisory
and goes to the `analyses` row of the submission, overwritten on every run.
"""

from dataclasses import asdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analysis.ai import detect_ai
from app.analysis.rules import check_rules
from app.analysis.similarity import fingerprint, similarity
from app.analysis.thresholds import PEER_SIMILAR
from app.judging.grade import primary_group_id, primary_groups
from app.models import AiSolution, Analysis, Group, GroupSettings, Submission

# languages whose constructs are parsed; others get similarity, AI signs, formatting
CONSTRUCT_LANGS = ("python", "cpp")

Prints = dict[int, frozenset[int]]


def _print(sub: Submission, prints: Prints) -> frozenset[int]:
    """A submission's source never changes, so its fingerprint is kept by id."""
    if sub.id not in prints:
        prints[sub.id] = fingerprint(sub.lang, sub.source)
    return prints[sub.id]


def _latest_of_others(session: Session, sub: Submission) -> list[Submission]:
    """The latest work of every other student on the same task, in any group."""
    latest: dict[int, Submission] = {}
    for other in session.scalars(
        select(Submission).where(
            Submission.task_id == sub.task_id, Submission.user_id != sub.user_id
        )
    ):
        seen = latest.get(other.user_id)
        if seen is None or (other.created_at, other.id) > (seen.created_at, seen.id):
            latest[other.user_id] = other
    return list(latest.values())


def _group_names(session: Session, course_id: int) -> dict[int, str]:
    """user id -> name of the student's primary group in the course."""
    primary = primary_groups(course_id)
    rows = session.execute(
        select(primary.c.user_id, Group.name).join(
            Group, Group.id == primary.c.group_id
        )
    )
    return {user_id: name for user_id, name in rows}


def _similar(session: Session, sub: Submission, prints: Prints) -> list[dict[str, Any]]:
    """Works of the same language at PEER_SIMILAR or more, most similar first."""
    mine = _print(sub, prints)
    found = [
        (score, peer)
        for peer in _latest_of_others(session, sub)
        if peer.lang == sub.lang
        and (score := similarity(mine, _print(peer, prints))) >= PEER_SIMILAR
    ]
    if not found:
        return []
    groups = _group_names(session, sub.task.practice.course_id)
    found.sort(key=lambda pair: (-pair[0], pair[1].id))
    return [
        {
            "submission_id": peer.id,
            "user_id": peer.user_id,
            "name": peer.user.name,
            "group": groups.get(peer.user_id, ""),
            "percent": round(100 * score),
        }
        for score, peer in found
    ]


def _strictness(session: Session, sub: Submission) -> str:
    """From the settings of the student's primary group for this practice."""
    practice = sub.task.practice
    group_id = primary_group_id(session, sub.user_id, practice.course_id)
    settings = session.get(GroupSettings, (practice.id, group_id)) if group_id else None
    return settings.strictness if settings else "normal"


def _statement(sub: Submission) -> str:
    """Statement and examples: hidden characters copied from them do not count."""
    examples = [ex.get("input", "") + ex.get("output", "") for ex in sub.task.examples]
    return "\n".join([sub.task.statement_md, *examples])


def analyze_submission(
    session: Session, sub: Submission, prints: Prints | None = None
) -> Analysis:
    prints = {} if prints is None else prints
    task = sub.task
    ai_solutions = session.scalars(
        select(AiSolution.source).where(
            AiSolution.task_id == task.id, AiSolution.lang == sub.lang
        )
    ).all()
    ai = detect_ai(sub.lang, sub.source, ai_solutions, statement=_statement(sub))
    findings = check_rules(
        sub.lang, sub.source, task.rules or {}, _strictness(session, sub)
    )
    analysis = session.get(Analysis, sub.id) or Analysis(submission_id=sub.id)
    session.add(analysis)
    analysis.findings = [asdict(f) for f in findings]
    analysis.similar_to = _similar(session, sub, prints)
    analysis.ai_level = ai.level
    analysis.reasons = [reason.as_json() for reason in ai.reasons]
    analysis.supported = sub.lang in CONSTRUCT_LANGS
    session.flush()
    return analysis


class Analyzer:
    """The worker's `analyze` hook; keeps fingerprints between the works it sees."""

    def __init__(self) -> None:
        self.prints: Prints = {}

    async def __call__(self, session: Session, sub: Submission) -> None:
        analyze_submission(session, sub, self.prints)
