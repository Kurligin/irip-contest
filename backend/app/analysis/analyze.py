"""Analysis of one checked work for the teacher's report: broken rules, similar works of
other students of the practice, the suspicion of a neural network and whether the work
is written in the student's usual hand.

The worker calls it after judging (`analyze` of `process_batch`); the result is advisory
and goes to the `analyses` row of the submission, overwritten on every run. Only Python
and C++ are analysed; other languages get `supported = False` and nothing else.
"""

import logging
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import asdict
from datetime import datetime
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.analysis import style
from app.analysis.ai import detect_ai
from app.analysis.rules import check_rules
from app.analysis.similarity import common_prints, fingerprint, similarity
from app.analysis.thresholds import PEER_SIMILAR
from app.judging.grade import primary_group_id, primary_groups
from app.models import (
    AiSolution,
    Analysis,
    Group,
    GroupSettings,
    Practice,
    Submission,
    Task,
)
from app.sandbox.langs import base_lang

log = logging.getLogger(__name__)

# the languages the analysis is made for; a work goes by its base language, C++ 17
# and C++ 20 alike
ANALYSED_LANGS = ("python", "cpp")
# fingerprints the worker keeps between works; the oldest go first
MAX_PRINTS = 5000


class Prints(OrderedDict[int, frozenset[int]]):
    """Fingerprints by submission id (a source never changes), at most `limit`."""

    def __init__(self, limit: int = MAX_PRINTS) -> None:
        super().__init__()
        self.limit = limit

    def of(self, sub: Submission) -> frozenset[int]:
        if sub.id in self:
            self.move_to_end(sub.id)
            return self[sub.id]
        self[sub.id] = fingerprint(base_lang(sub.lang), sub.source)
        while len(self) > self.limit:
            self.popitem(last=False)
        return self[sub.id]


def _latest(session: Session, task_id: int) -> dict[int, Submission]:
    """The latest work of every student on a task, in any group: one query."""
    last = (
        select(Submission.user_id, func.max(Submission.created_at).label("at"))
        .where(Submission.task_id == task_id)
        .group_by(Submission.user_id)
        .subquery()
    )
    rows = session.scalars(
        select(Submission)
        .join(
            last,
            and_(
                Submission.user_id == last.c.user_id,
                Submission.created_at == last.c.at,
            ),
        )
        .where(Submission.task_id == task_id)
    )
    latest: dict[int, Submission] = {}
    for row in rows:  # two works at the same moment: the later id wins
        seen = latest.get(row.user_id)
        if seen is None or row.id > seen.id:
            latest[row.user_id] = row
    return latest


def _group_names(session: Session, course_id: int) -> dict[int, tuple[int, str]]:
    """user id -> (id, name) of the student's primary group in the course."""
    primary = primary_groups(course_id)
    rows = session.execute(
        select(primary.c.user_id, Group.id, Group.name).join(
            Group, Group.id == primary.c.group_id
        )
    )
    return {user_id: (group_id, name) for user_id, group_id, name in rows}


def _first_like(
    history: list[Submission], paired: Submission, target: Submission, prints: Prints
) -> Submission:
    """The student's earliest work that already was `paired`, the one similar to
    `target`: sending the solution again does not make its author the second. The
    early work must be about the whole of it: a stub sent in advance is contained in
    any solution and proves nothing."""

    def same(s: Submission) -> bool:
        if base_lang(s.lang) != base_lang(paired.lang):
            return False
        a, ours, theirs = prints.of(s), prints.of(paired), prints.of(target)
        # the whole of either side: the author may have added to his work since
        return similarity(a, theirs) >= PEER_SIMILAR and any(
            len(a & b) >= PEER_SIMILAR * max(len(a), len(b)) for b in (ours, theirs)
        )

    return min([paired, *filter(same, history)], key=_sent)


def _sent(sub: Submission) -> tuple[datetime, int]:
    return sub.created_at, sub.id


def _entry(
    peer: Submission,
    score: float,
    groups: dict[int, tuple[int, str]],
    first: Submission,
    other: Submission,
) -> dict[str, Any]:
    """`first` is the peer's earliest work of the pair, `other` is the other side's."""
    group_id, group = groups.get(peer.user_id, (None, ""))
    return {
        "submission_id": peer.id,
        "user_id": peer.user_id,
        "name": peer.user.name,
        "group": group,
        "group_id": group_id,
        "percent": round(100 * score),
        "sent_at": first.created_at.isoformat(),
        "earlier": _sent(first) < _sent(other),
    }


def _ordered(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(entries, key=lambda e: (-e["percent"], e["submission_id"]))


def _similar(
    session: Session,
    sub: Submission,
    others: list[Submission],
    prints: Prints,
    is_latest: bool,
) -> list[dict[str, Any]]:
    """Works of other students at PEER_SIMILAR or more, most similar first. When this
    is the student's latest work, the others' rows learn about it too: a work checked
    earlier finds out about a later copy, and an old pair goes when it is no more."""
    mine = prints.of(sub)
    scores = {
        peer.id: similarity(mine, prints.of(peer))
        for peer in others
        if base_lang(peer.lang) == base_lang(sub.lang)
    }
    if not scores and not is_latest:
        return []
    groups = _group_names(session, sub.task.practice.course_id)
    by_id = {peer.id: peer for peer in others}
    alike = {by_id[i]: score for i, score in scores.items() if score >= PEER_SIMILAR}
    history: dict[int, list[Submission]] = {}
    for s in session.scalars(
        select(Submission).where(
            Submission.task_id == sub.task_id,
            Submission.user_id.in_([sub.user_id, *(p.user_id for p in alike)]),
        )
    ):
        history.setdefault(s.user_id, []).append(s)
    # (the peer's earliest work like this one, this student's earliest like the peer's)
    firsts = {
        peer.id: (
            _first_like(history[peer.user_id], peer, sub, prints),
            _first_like(history[sub.user_id], sub, peer, prints),
        )
        for peer in alike
    }
    if is_latest:
        for peer in others:
            row = session.get(Analysis, peer.id)
            if row is None or not row.supported:
                continue
            kept = [e for e in row.similar_to or [] if e["user_id"] != sub.user_id]
            if peer in alike:
                theirs, ours = firsts[peer.id]
                kept.append(_entry(sub, alike[peer], groups, ours, theirs))
            row.similar_to = _ordered(kept)
    return _ordered(
        [_entry(peer, score, groups, *firsts[peer.id]) for peer, score in alike.items()]
    )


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


def _base(sub: Submission, works: list[Submission], prints: Prints) -> frozenset[int]:
    """The reference and the code most works of the task share: taken away before the
    match with the neural network's solution."""
    task = sub.task
    lang = base_lang(sub.lang)
    base = common_prints([prints.of(w) for w in works if base_lang(w.lang) == lang])
    if task.reference_source and task.reference_lang == lang:
        base |= fingerprint(lang, task.reference_source)
    return base


# (practice, language) -> (what the norm was counted from, the norm)
Norms = dict[tuple[int, str], tuple[tuple[int, int | None], style.Norm | None]]


def _histories(
    session: Session, lang: str, works: Iterable[Any]
) -> dict[int, list[style.Features]]:
    """user id -> habits of his works, the latest of every task. `works` are rows
    (submission, user, task, language, features), the latest first. A work too short to
    show a hand is passed over for an earlier one: stubs sent in advance neither enter
    the profile nor push the real works out of it."""
    found: dict[tuple[int, int], style.Features] = {}
    for sub_id, user_id, task_id, sub_lang, work in works:
        if base_lang(sub_lang) != lang or (user_id, task_id) in found:
            continue
        if work is None:  # analysed before the features were kept, or never analysed
            work = style.features(lang, session.get_one(Submission, sub_id).source)
            row = session.get(Analysis, sub_id)
            if row is not None:
                row.style_features = work
        if style.long_enough(work):
            found[user_id, task_id] = work
    histories: dict[int, list[style.Features]] = {}
    for (user_id, _), work in found.items():
        histories.setdefault(user_id, []).append(work)
    return histories


_WORK = (
    Submission.id,
    Submission.user_id,
    Submission.task_id,
    Submission.lang,
    Analysis.style_features,
)
_LATEST_FIRST = (Submission.created_at.desc(), Submission.id.desc())


def _norm(
    session: Session, practice: Practice, lang: str, norms: Norms
) -> style.Norm | None:
    """Over the analysed works of everyone on the course in its other practices: the
    answers handed in to this one must not set the threshold they are measured by.
    Counted again only when another practice gets new analyses."""
    others = (
        Practice.course_id == practice.course_id,
        Practice.id != practice.id,
    )
    stamp = session.execute(
        select(func.count(), func.max(Submission.id))
        .select_from(Analysis)
        .join(Submission)
        .join(Task)
        .join(Practice)
        .where(*others)
    ).one()
    seen = norms.get((practice.id, lang))
    if seen is None or seen[0] != tuple(stamp):
        rows = session.execute(
            select(*_WORK)
            .join(Analysis)
            .join(Task, Task.id == Submission.task_id)
            .join(Practice)
            .where(*others)
            .order_by(*_LATEST_FIRST)
        )
        histories = _histories(session, lang, rows)
        seen = tuple(stamp), style.norm(histories.values())
        norms[practice.id, lang] = seen
    return seen[1]


def _style(
    session: Session, sub: Submission, work: style.Features, norms: Norms
) -> dict[str, Any] | None:
    """This work against the student's earlier ones in other practices, of any course:
    two borrowed answers in one practice would otherwise vouch for the third."""
    lang = base_lang(sub.lang)
    rows = session.execute(
        select(*_WORK)
        .outerjoin(Analysis)
        .where(
            Submission.user_id == sub.user_id,
            Submission.task_id.not_in(
                select(Task.id).where(Task.practice_id == sub.task.practice_id)
            ),
            Submission.created_at < sub.created_at,
        )
        .order_by(*_LATEST_FIRST)
    )
    past = _histories(session, lang, rows).get(sub.user_id, [])
    return style.compare(work, past, _norm(session, sub.task.practice, lang, norms))


def analyze_submission(
    session: Session,
    sub: Submission,
    prints: Prints | None = None,
    norms: Norms | None = None,
) -> Analysis:
    prints = Prints() if prints is None else prints
    analysis = session.get(Analysis, sub.id) or Analysis(submission_id=sub.id)
    session.add(analysis)
    lang = base_lang(sub.lang)
    analysis.supported = lang in ANALYSED_LANGS
    if not analysis.supported:
        analysis.findings = []
        analysis.similar_to = []
        analysis.ai_level = "none"
        analysis.reasons = []
        analysis.style = None
        session.flush()
        return analysis
    task = sub.task
    latest = _latest(session, task.id)
    others = [w for user, w in latest.items() if user != sub.user_id]
    is_latest = latest.get(sub.user_id) is sub
    strictness = _strictness(session, sub)
    ai_solutions = session.scalars(
        select(AiSolution.source).where(
            AiSolution.task_id == task.id, AiSolution.lang == lang
        )
    ).all()
    ai = detect_ai(
        lang,
        sub.source,
        ai_solutions,
        statement=_statement(sub),
        base=_base(sub, list(latest.values()), prints),
        style=strictness != "soft",
    )
    findings = check_rules(lang, sub.source, task.rules or {}, strictness)
    analysis.findings = [asdict(f) for f in findings]
    analysis.similar_to = _similar(session, sub, others, prints, is_latest)
    analysis.ai_level = ai.level
    analysis.reasons = [reason.as_json() for reason in ai.reasons]
    analysis.style = None
    session.flush()
    try:
        # its own savepoint: a failure here costs only the note on style
        with session.begin_nested():
            work = style.features(lang, sub.source)
            analysis.style_features = work
            analysis.style = _style(session, sub, work, {} if norms is None else norms)
    except Exception:
        log.exception("style of submission %s failed", sub.id)
    return analysis


class Analyzer:
    """The worker's `analyze` hook; keeps fingerprints and the norms of style between
    the works it sees."""

    def __init__(self, max_prints: int = MAX_PRINTS) -> None:
        self.prints = Prints(max_prints)
        self.norms: Norms = {}

    async def __call__(self, session: Session, sub: Submission) -> None:
        analyze_submission(session, sub, self.prints, self.norms)
