from datetime import UTC, datetime, timedelta

from app.judging.grade import pick_counted, task_score
from app.models import Submission

DEADLINE = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def _sub(sub_id: int, minutes: int) -> Submission:
    return Submission(
        id=sub_id,
        created_at=DEADLINE + timedelta(minutes=minutes),
        late=minutes > 0,
    )


def test_proportional() -> None:
    assert task_score(["OK", "OK", "WA", "TLE"], 2.0, "proportional") == 1.0


def test_proportional_rounding() -> None:
    assert task_score(["OK", "WA", "WA"], 1.0, "proportional") == 0.33


def test_all_or_nothing() -> None:
    assert task_score(["OK", "WA"], 2.0, "all_or_nothing") == 0.0
    assert task_score(["OK", "OK"], 2.0, "all_or_nothing") == 2.0


def test_ce_is_zero() -> None:
    assert task_score(["CE"] * 3, 2.0, "proportional") == 0.0


def test_empty_is_zero() -> None:
    assert task_score([], 2.0, "proportional") == 0.0
    assert task_score([], 2.0, "all_or_nothing") == 0.0


def test_pick_counted_last_on_time() -> None:
    subs = [_sub(1, -30), _sub(2, -5), _sub(3, 10)]
    counted, has_late = pick_counted(subs, DEADLINE)
    assert counted is subs[1]
    assert has_late is True


def test_pick_counted_unordered_input() -> None:
    subs = [_sub(2, -5), _sub(1, -30)]
    counted, has_late = pick_counted(subs, DEADLINE)
    assert counted is subs[0]
    assert has_late is False


def test_pick_counted_only_late() -> None:
    subs = [_sub(1, 5), _sub(2, 20)]
    counted, has_late = pick_counted(subs, DEADLINE)
    assert counted is subs[1]
    assert has_late is True


def test_pick_counted_empty() -> None:
    assert pick_counted([], DEADLINE) == (None, False)
