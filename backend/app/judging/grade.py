from datetime import datetime

from app.judging.compare import Verdict
from app.models import Submission


def task_score(verdicts: list[Verdict], max_score: float, scoring: str) -> float:
    """Preliminary score: share of passed tests, or all-or-nothing."""
    if not verdicts:
        return 0.0
    passed = verdicts.count("OK")
    if scoring == "all_or_nothing":
        return round(max_score, 2) if passed == len(verdicts) else 0.0
    return round(max_score * passed / len(verdicts), 2)


def pick_counted(
    subs: list[Submission], deadline: datetime
) -> tuple[Submission | None, bool]:
    """Last submission before the deadline (else the last late one) and a late flag."""
    ordered = sorted(subs, key=lambda s: s.created_at)
    on_time = [s for s in ordered if s.created_at <= deadline]
    has_late = len(on_time) < len(ordered)
    if on_time:
        return on_time[-1], has_late
    return (ordered[-1] if ordered else None), has_late
