import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.analysis import analyze, style
from app.analysis.analyze import Analyzer, analyze_submission
from app.models import Analysis, Course, Practice, Submission, Task, User

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)

# one habit: short names, two spaces, no comments
USUAL = """n=int(input())
a=list(map(int,input().split()))
s={start}
for i in range(n):
  if a[i]>{limit}:
    s=s+1
print(s,n)
"""

OTHER = '''"""Подсчёт подходящих элементов массива."""


def count_matching_elements(numbers: list[int], lower_limit: int) -> int:
    """Возвращает количество элементов больше заданной границы."""
    matching_count = 0
    # Перебираем все элементы исходного массива по порядку
    for current_number in numbers:
        if current_number > lower_limit:
            matching_count += 1
    return matching_count


if __name__ == "__main__":
    numbers = list(map(int, input().split()))
    print(count_matching_elements(numbers, 0))
'''

# another student: habits of the course differ between people
NEAT = OTHER.replace("lower_limit", "border{start}").replace("> 0", "> {limit}")
STUB = "print(1)\n"


def usual(k: int) -> str:
    return USUAL.format(start=k, limit=k + 1)


class Course10:
    """Ten students with five past practices of one task each, and the new practice."""

    def __init__(self, session: Session) -> None:
        self.session = session
        course = Course(lti_context_id="c1")
        self.tasks = [
            Task(
                practice=Practice(course=course, lti_resource_link_id=f"r{n}"),
                position=1,
                title="T",
                max_score=1,
            )
            for n in range(6)
        ]
        self.users = [User(lti_sub=f"s{n}", name=f"Студент {n}") for n in range(10)]
        session.add_all([*self.tasks, *self.users])
        session.flush()

    def send(
        self, user: int, task: int, source: str, day: float, lang: str = "python"
    ) -> Submission:
        sub = Submission(
            user=self.users[user],
            task=self.tasks[task],
            lang=lang,
            source=source,
            created_at=NOW + timedelta(days=day),
        )
        self.session.add(sub)
        self.session.flush()
        return sub

    def past(self, user: int, works: int = 5) -> None:
        for task in range(works):
            text = usual(task) if user % 2 == 0 else NEAT.replace("{start}", str(task))
            self.analysed(self.send(user, task, text, task))

    def analysed(self, sub: Submission) -> None:
        self.session.add(Analysis(submission_id=sub.id))
        self.session.flush()


@pytest.fixture
def course(session: Session) -> Course10:
    course = Course10(session)
    for user in range(1, 10):
        course.past(user)
    return course


def judged(course: Course10, source: str, lang: str = "python") -> dict | None:
    sub = course.send(0, 5, source, 10, lang)
    return analyze_submission(course.session, sub).style


def test_change_of_hand_is_told_in_words(course: Course10) -> None:
    course.past(0)
    result = judged(course, OTHER)
    assert result is not None
    assert (result["state"], result["works"]) == ("changed", 5)
    assert 2 <= len(result["reasons"]) <= 4
    names = next(r for r in result["reasons"] if r["title"] == "Имена")
    assert names["usual"].startswith("короткие (")
    assert names["now"].startswith("длинные (")


def test_usual_hand_has_no_reasons(course: Course10) -> None:
    course.past(0)
    assert judged(course, usual(7)) == {"state": "usual", "works": 5, "reasons": []}


def test_style_does_not_touch_the_rest(course: Course10) -> None:
    sub = course.send(0, 5, OTHER, 10)
    before = analyze_submission(course.session, sub)
    rest = (before.ai_level, before.reasons, before.similar_to, before.findings)
    assert before.style == {"state": "few", "works": 0, "reasons": []}
    course.past(0)
    after = analyze_submission(course.session, sub)
    assert after.style is not None and after.style["state"] == "changed"
    assert (after.ai_level, after.reasons, after.similar_to, after.findings) == rest


def test_few_past_works_no_conclusion(course: Course10) -> None:
    course.past(0, works=2)
    assert judged(course, OTHER) == {"state": "few", "works": 2, "reasons": []}


def test_few_works_on_the_course_no_conclusion(session: Session) -> None:
    course = Course10(session)
    course.past(0)
    assert judged(course, OTHER) == {"state": "few", "works": 5, "reasons": []}


def test_only_earlier_works_on_other_tasks_in_the_language(course: Course10) -> None:
    course.past(0, works=3)
    course.send(0, 3, usual(1), 11)  # sent later
    course.send(0, 5, usual(1), 9)  # the same task
    course.send(0, 4, usual(1), 9, lang="cpp")
    result = judged(course, OTHER)
    assert result is not None and result["works"] == 3


def test_works_of_the_same_practice_are_not_the_profile(course: Course10) -> None:
    course.past(0, works=3)
    neighbour = Task(
        practice=course.tasks[5].practice, position=2, title="T", max_score=1
    )
    course.tasks.append(neighbour)
    course.session.add(neighbour)
    course.session.flush()
    course.send(0, 6, OTHER, 9)
    result = judged(course, OTHER)
    assert result is not None
    assert (result["state"], result["works"]) == ("changed", 3)


def test_one_work_for_a_task_the_latest(course: Course10) -> None:
    course.past(0, works=3)
    for task in range(3):
        course.send(0, task, OTHER, 5 + task)
    result = judged(course, OTHER)
    # the profile is the latest three, all in this hand
    assert result == {"state": "usual", "works": 3, "reasons": []}


@pytest.mark.parametrize("stub", [STUB, "", "# мусор\n" * 200])
def test_stubs_do_not_blur_the_profile(course: Course10, stub: str) -> None:
    course.past(0, works=3)
    for task in range(5):  # over the real works and for tasks never solved
        course.send(0, task, stub, 8)
    result = judged(course, OTHER)
    assert result is not None
    assert (result["state"], result["works"]) == ("changed", 3)


def test_too_short_a_work_and_other_languages_are_not_judged(course: Course10) -> None:
    course.past(0)
    assert judged(course, STUB) is None
    assert judged(course, "package main", lang="go") is None


def test_features_are_kept_and_not_counted_again(
    course: Course10, monkeypatch: pytest.MonkeyPatch
) -> None:
    course.past(0)
    judged(course, OTHER)
    calls = []
    real = style.features

    def counting(lang: str, source: str) -> style.Features:
        calls.append(source)
        return real(lang, source)

    monkeypatch.setattr(style, "features", counting)
    course.session.expire_all()  # read back from the database
    result = judged(course, OTHER)
    assert calls == [OTHER]
    assert result is not None and result["state"] == "changed"


def test_norm_is_counted_once_until_new_analyses(
    course: Course10, monkeypatch: pytest.MonkeyPatch
) -> None:
    course.past(0)
    calls = []
    real = style.norm

    def counting(histories: object) -> style.Norm | None:
        calls.append(1)
        return real(histories)  # type: ignore[arg-type]

    monkeypatch.setattr(style, "norm", counting)
    analyzer = Analyzer()
    sub = course.send(0, 5, OTHER, 10)
    for _ in range(2):
        analyze_submission(course.session, sub, analyzer.prints, analyzer.norms)
    assert len(calls) == 1
    course.analysed(course.send(1, 0, usual(3), 6))  # another practice was run
    analyze_submission(course.session, sub, analyzer.prints, analyzer.norms)
    assert len(calls) == 2


def test_failure_of_style_keeps_the_analysis(
    course: Course10,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broken(*args: object) -> None:
        course.session.add(Analysis(submission_id=10**6))
        course.session.flush()  # a database error, not only a Python one

    monkeypatch.setattr(analyze, "_style", broken)
    sub = course.send(0, 5, OTHER, 10)
    with caplog.at_level(logging.ERROR):
        analysis = analyze_submission(course.session, sub)
    assert "style of submission" in caplog.text
    course.session.commit()
    assert analysis.style is None and analysis.supported is True
    assert course.session.get(Analysis, sub.id) is analysis


def test_cpp_habits() -> None:
    source = (
        "#include <bits/stdc++.h>\nusing namespace std;\nint main()\n{\n"
        "\tint n;\n\tcin>>n;\n\tfor(int i=0;i<n;++i) cout<<i<<endl;\n}\n"
    )
    found = style.features("cpp", source)
    assert found["cpp_bits"] == found["cpp_endl"] == found["cpp_preinc"] == 1.0
    assert found["cpp_allman"] == found["indent_tab"] == 1.0
    assert found["op_space"] == 0 and found["comment_ratio"] == 0
    assert found["names"] == ["i", "n"]  # cin, cout, main are not the student's


@pytest.mark.parametrize("lang", ["python", "cpp"])
def test_empty_and_huge_sources(lang: str) -> None:
    assert style.features(lang, "")["tokens"] == 0
    style.features(lang, "a" * 250_000)  # one name: no quadratic search
