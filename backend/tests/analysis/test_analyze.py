import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.analysis.analyze import Analyzer, analyze_submission
from app.models import (
    AiSolution,
    Analysis,
    Course,
    Group,
    GroupSettings,
    Membership,
    Practice,
    Submission,
    Task,
    User,
)

MERGE = """def merge_sort(a):
    if len(a) <= 1:
        return a
    m = len(a) // 2
    left = merge_sort(a[:m])
    right = merge_sort(a[m:])
    res = []
    i = j = 0
    while i < len(left) and j < len(right):
        if left[i] <= right[j]:
            res.append(left[i])
            i += 1
        else:
            res.append(right[j])
            j += 1
    res.extend(left[i:])
    res.extend(right[j:])
    return res


n = int(input())
a = list(map(int, input().split()))
print(*merge_sort(a))
"""

# the same with other names and a comment: a copy
COPY = (
    MERGE.replace("left", "l")
    .replace("right", "r")
    .replace("res", "out")
    .replace("def merge_sort", "# сортировка\ndef merge_sort")
)

BINSEARCH = """def first(a, x):
    lo, hi = 0, len(a)
    while lo < hi:
        mid = (lo + hi) // 2
        if a[mid] < x:
            lo = mid + 1
        else:
            hi = mid
    if lo < len(a) and a[lo] == x:
        return lo + 1
    return -1


n = int(input())
a = list(map(int, input().split()))
q = int(input())
xs = list(map(int, input().split()))
print(*[first(a, x) for x in xs])
"""

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


@dataclass
class World:
    task: Task
    g1: Group
    g2: Group
    s1: User
    s2: User
    s3: User


@pytest.fixture
def world(session: Session) -> World:
    course = Course(lti_context_id="c1")
    g1 = Group(course=course, moodle_group_id=1, name="ИКБО-01-26")
    g2 = Group(course=course, moodle_group_id=2, name="ИКБО-02-26")
    practice = Practice(course=course, lti_resource_link_id="r1", title="P")
    task = Task(
        practice=practice,
        position=1,
        title="Сортировка",
        statement_md="Выведите «Ответ:\u00a042», если массив пуст.",
        examples=[{"input": "3\n3 1 2\n", "output": "1 2 3\n"}],
        max_score=10,
        rules={"forbidden": ["builtin_sort"], "forbidden_libs": ["heapq"]},
    )
    users = [User(lti_sub=f"s{n}", name=f"Студент {n}") for n in (1, 2, 3)]
    session.add_all([course, g1, g2, practice, task, *users])
    session.flush()
    s1, s2, s3 = users
    session.add_all(
        [
            Membership(user_id=s1.id, group_id=g1.id),
            Membership(user_id=s2.id, group_id=g1.id),
            Membership(user_id=s3.id, group_id=g2.id),
        ]
    )
    session.flush()
    return World(task, g1, g2, s1, s2, s3)


def submit(
    session: Session,
    user: User,
    task: Task,
    source: str,
    lang: str = "python",
    minutes: int = 0,
) -> Submission:
    sub = Submission(
        user=user,
        task=task,
        lang=lang,
        source=source,
        created_at=NOW + timedelta(minutes=minutes),
    )
    session.add(sub)
    session.flush()
    return sub


def test_forbidden_construct_is_a_finding(session: Session, world: World) -> None:
    sub = submit(session, world.s1, world.task, "print(*sorted([3, 1]))\n")
    analysis = analyze_submission(session, sub)
    assert analysis.findings == [
        {
            "kind": "forbidden",
            "construct": "builtin_sort",
            "line": 1,
            "text": "Запрещено: встроенная сортировка",
        }
    ]
    assert analysis.supported is True


def test_copy_from_another_group_is_found(session: Session, world: World) -> None:
    mine = submit(session, world.s1, world.task, MERGE)
    theirs = submit(session, world.s3, world.task, COPY)
    analysis = analyze_submission(session, mine)
    [peer] = analysis.similar_to
    assert peer["submission_id"] == theirs.id
    assert peer["user_id"] == world.s3.id
    assert peer["name"] == "Студент 3"
    assert peer["group"] == "ИКБО-02-26"
    # the link to that work opens its group's report without searching every group
    assert peer["group_id"] == world.g2.id
    assert peer["percent"] >= 80


def test_other_language_and_own_works_are_not_compared(
    session: Session, world: World
) -> None:
    submit(session, world.s1, world.task, MERGE, minutes=-10)
    mine = submit(session, world.s1, world.task, MERGE)
    submit(session, world.s2, world.task, MERGE, lang="cpp")
    assert analyze_submission(session, mine).similar_to == []


def test_only_the_latest_work_of_a_peer_counts(session: Session, world: World) -> None:
    mine = submit(session, world.s1, world.task, MERGE)
    submit(session, world.s2, world.task, COPY, minutes=-10)
    submit(session, world.s2, world.task, BINSEARCH)
    assert analyze_submission(session, mine).similar_to == []


def test_ai_suspicion_from_the_ai_solution(session: Session, world: World) -> None:
    session.add(AiSolution(task_id=world.task.id, lang="python", source=MERGE))
    session.add(AiSolution(task_id=world.task.id, lang="cpp", source=BINSEARCH))
    sub = submit(session, world.s1, world.task, MERGE)
    analysis = analyze_submission(session, sub)
    # one soft sign: listed for the work screen, no flag
    assert analysis.ai_level == "none"
    assert analysis.reasons == [{"text": "Совпадение с решением нейросети: 100 %"}]


def test_reference_is_taken_away_before_the_ai_match(
    session: Session, world: World
) -> None:
    # the honest standard solution has nothing of its own once the reference is gone
    world.task.reference_lang = "python"
    world.task.reference_source = MERGE
    session.add(AiSolution(task_id=world.task.id, lang="python", source=MERGE))
    sub = submit(session, world.s1, world.task, MERGE)
    assert analyze_submission(session, sub).reasons == []


def test_hidden_character_from_the_statement_is_not_counted(
    session: Session, world: World
) -> None:
    sub = submit(session, world.s1, world.task, 'print("Ответ:\u00a042")\n')
    analysis = analyze_submission(session, sub)
    assert analysis.ai_level == "none"
    assert analysis.reasons == []


def test_hidden_character_in_code_is_strong(session: Session, world: World) -> None:
    sub = submit(session, world.s1, world.task, "x\u00a0= 1\n")
    analysis = analyze_submission(session, sub)
    assert analysis.ai_level == "strong"
    assert analysis.reasons[0]["ref"] == {"line": 1, "label": "строка 1"}


def test_strict_group_adds_formatting(session: Session, world: World) -> None:
    session.add(
        GroupSettings(
            practice_id=world.task.practice_id,
            group_id=world.g1.id,
            strictness="strict",
        )
    )
    sub = submit(session, world.s1, world.task, "x = 1" + " " * 130 + "\n")
    kinds = [f["kind"] for f in analyze_submission(session, sub).findings]
    assert kinds == ["formatting"]


def test_normal_group_has_no_formatting(session: Session, world: World) -> None:
    sub = submit(session, world.s1, world.task, "x = 1" + " " * 130 + "\n")
    assert analyze_submission(session, sub).findings == []


def test_rerun_overwrites_the_same_row(session: Session, world: World) -> None:
    sub = submit(session, world.s1, world.task, "print(*sorted([3, 1]))\n")
    analyze_submission(session, sub)
    world.task.rules = {"forbidden": [], "forbidden_libs": []}
    analysis = analyze_submission(session, sub)
    assert analysis.findings == []
    count = session.scalar(select(func.count()).select_from(Analysis))
    assert count == 1


def test_cpp_variants_are_analysed_as_cpp(session: Session, world: World) -> None:
    code = (
        "#include <algorithm>\nint main() { int a[2] = {2, 1}; std::sort(a, a + 2); }\n"
    )
    mine = submit(session, world.s1, world.task, code, lang="cpp20")
    submit(session, world.s2, world.task, code, lang="cpp")  # stored before variants
    analysis = analyze_submission(session, mine)
    assert analysis.supported is True
    assert [peer["name"] for peer in analysis.similar_to] == ["Студент 2"]


def test_other_languages_are_not_analyzed(session: Session, world: World) -> None:
    java = "class Main { public static void main(String[] a) { } }  // x\u00a0y\n"
    mine = submit(session, world.s1, world.task, java, lang="java")
    submit(session, world.s2, world.task, java, lang="java")
    analysis = analyze_submission(session, mine)
    assert analysis.supported is False
    assert analysis.findings == []
    assert analysis.similar_to == []
    assert analysis.ai_level == "none"
    assert analysis.reasons == []


def test_earlier_work_learns_about_a_later_copy(session: Session, world: World) -> None:
    first = submit(session, world.s3, world.task, COPY, minutes=-30)
    assert analyze_submission(session, first).similar_to == []
    later = submit(session, world.s1, world.task, MERGE)
    analyze_submission(session, later)
    [peer] = session.get(Analysis, first.id).similar_to
    assert peer["submission_id"] == later.id
    assert peer["group"] == "ИКБО-01-26"


def test_the_first_to_send_is_told_from_the_rest(
    session: Session, world: World
) -> None:
    first = submit(session, world.s1, world.task, MERGE, minutes=-60)
    copy = submit(session, world.s2, world.task, COPY, minutes=-30)
    # the author sends it again after the copy, and is still the first
    again = submit(session, world.s1, world.task, MERGE + "# v2\n")
    analyze_submission(session, copy)
    analyze_submission(session, again)
    [theirs] = session.get(Analysis, copy.id).similar_to
    assert (theirs["user_id"], theirs["earlier"]) == (world.s1.id, True)
    assert theirs["sent_at"] == first.created_at.isoformat()
    [mine] = session.get(Analysis, again.id).similar_to
    assert (mine["user_id"], mine["earlier"]) == (world.s2.id, False)


def test_the_author_who_added_to_the_work_is_still_the_first(
    session: Session, world: World
) -> None:
    first = submit(session, world.s1, world.task, MERGE, minutes=-60)
    copy = submit(session, world.s2, world.task, COPY, minutes=-30)
    more = submit(session, world.s1, world.task, MERGE + BINSEARCH)
    analyze_submission(session, copy)
    analyze_submission(session, more)
    [theirs] = session.get(Analysis, copy.id).similar_to
    assert theirs["earlier"] is True
    assert theirs["sent_at"] == first.created_at.isoformat()
    [mine] = session.get(Analysis, more.id).similar_to
    assert mine["earlier"] is False


def test_an_unlike_early_work_does_not_make_one_first(
    session: Session, world: World
) -> None:
    submit(session, world.s1, world.task, BINSEARCH, minutes=-60)
    submit(session, world.s2, world.task, MERGE, minutes=-30)
    copy = submit(session, world.s1, world.task, COPY)
    [peer] = analyze_submission(session, copy).similar_to
    assert peer["earlier"] is True


def test_a_stub_sent_in_advance_does_not_make_one_first(
    session: Session, world: World
) -> None:
    stub = MERGE[: len(MERGE) // 3]
    submit(session, world.s1, world.task, stub, minutes=-60)
    submit(session, world.s2, world.task, MERGE, minutes=-30)
    copy = submit(session, world.s1, world.task, COPY)
    [peer] = analyze_submission(session, copy).similar_to
    assert peer["earlier"] is True


def test_resubmission_drops_the_old_pair(session: Session, world: World) -> None:
    theirs = submit(session, world.s3, world.task, COPY, minutes=-30)
    analyze_submission(session, submit(session, world.s1, world.task, MERGE))
    analyze_submission(session, theirs)
    assert len(session.get(Analysis, theirs.id).similar_to) == 1
    # s1 sends a different solution: s3's work is no longer similar to s1's latest
    analyze_submission(
        session, submit(session, world.s1, world.task, BINSEARCH, minutes=5)
    )
    assert session.get(Analysis, theirs.id).similar_to == []


def test_soft_strictness_leaves_style_out(session: Session, world: World) -> None:
    session.add(
        GroupSettings(
            practice_id=world.task.practice_id,
            group_id=world.g1.id,
            strictness="soft",
        )
    )
    source = 'def f(a: int) -> int:\n    """Возвращает a."""\n    return a\n'
    sub = submit(session, world.s1, world.task, source)
    assert analyze_submission(session, sub).reasons == []


def test_analyzer_is_the_worker_hook(session: Session, world: World) -> None:
    sub = submit(session, world.s1, world.task, "print(*sorted([3, 1]))\n")
    asyncio.run(Analyzer()(session, sub))
    assert session.get(Analysis, sub.id) is not None


def test_analyzer_reuses_fingerprints(
    session: Session, world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.analysis import analyze

    calls = []
    real = analyze.fingerprint

    def counting(lang: str, source: str) -> frozenset[int]:
        calls.append(source)
        return real(lang, source)

    monkeypatch.setattr(analyze, "fingerprint", counting)
    subs = [submit(session, u, world.task, MERGE) for u in (world.s1, world.s2)]
    analyzer = Analyzer()
    for sub in subs:
        asyncio.run(analyzer(session, sub))
    # two works, each fingerprinted once, though each is also the other's peer
    assert len(calls) == 2


def test_analyzer_keeps_a_bounded_cache(session: Session, world: World) -> None:
    analyzer = Analyzer(max_prints=2)
    for user, source in [(world.s1, MERGE), (world.s2, COPY), (world.s3, BINSEARCH)]:
        asyncio.run(analyzer(session, submit(session, user, world.task, source)))
    assert len(analyzer.prints) <= 2
