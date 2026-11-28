from datetime import UTC, datetime, timedelta

import pytest

from app.judging.grade import only_examples, pick_counted, task_score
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


def test_empty_is_none() -> None:
    assert task_score([], 2.0, "proportional") is None
    assert task_score([], 2.0, "all_or_nothing") is None


def test_internal_error_is_none() -> None:
    assert task_score(["OK", "IE", "OK"], 2.0, "proportional") is None
    assert task_score(["IE"], 2.0, "all_or_nothing") is None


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


def test_pick_counted_no_deadline() -> None:
    subs = [_sub(2, 30), _sub(1, -30)]
    assert pick_counted(subs, None) == (subs[0], False)


def test_pick_counted_same_time_by_id() -> None:
    subs = [_sub(3, -5), _sub(2, -5)]
    counted, _ = pick_counted(subs, DEADLINE)
    assert counted is subs[0]
    assert pick_counted(subs, None)[0] is subs[0]


# --- passes only the statement examples ----------------------------------------

EXAMPLES_OK = [("example", "OK"), ("example", "OK")]


def test_only_examples_true() -> None:
    hidden = [("edge", "WA"), ("killer", "WA"), ("easy", "WA"), ("medium", "WA")]
    assert only_examples(EXAMPLES_OK + hidden)


@pytest.mark.parametrize("failure", ["TLE", "RE", "IE", "MLE", "OLE", "CE"])
def test_slow_or_crashing_hidden_tests_are_not_printed_answers(failure: str) -> None:
    # a slow solution or a sandbox failure is not printing ready answers
    hidden = [("edge", "WA"), ("killer", failure), ("easy", "WA")]
    assert not only_examples(EXAMPLES_OK + hidden)


def test_one_hidden_passed_is_false() -> None:
    hidden = [("edge", "WA"), ("killer", "TLE"), ("easy", "OK")]
    assert not only_examples(EXAMPLES_OK + hidden)


def test_example_failed_is_false() -> None:
    results = [("example", "OK"), ("example", "WA"), *[("edge", "WA")] * 3]
    assert not only_examples(results)


def test_too_few_hidden_is_false() -> None:
    assert not only_examples(EXAMPLES_OK + [("edge", "WA"), ("killer", "WA")])


def test_no_examples_is_false() -> None:
    assert not only_examples([("edge", "WA")] * 4)
