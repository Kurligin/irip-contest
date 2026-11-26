from datetime import datetime

from app.judging.compare import Verdict
from app.models import Submission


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
