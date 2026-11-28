from app.judging.comment import TaskOutcome, draft_comment


def done(number: int, **kw: object) -> TaskOutcome:
    fields: dict = {"submitted": True, "passed": 10, "total": 10, "error": False}
    fields.update(kw)
    return TaskOutcome(
        number=number,
        forbidden=list(kw.get("forbidden", [])),
        **{k: v for k, v in fields.items() if k != "forbidden"},
    )


def test_everything_counted() -> None:
    assert draft_comment([done(1), done(2)]) == "Засчитаны все задачи."


def test_all_but_one_like_a_teacher_writes() -> None:
    outcomes = [done(1), done(2), done(3), done(4, forbidden=["встроенная сортировка"])]
    assert draft_comment(outcomes) == (
        "Засчитано всё, кроме 4 (запрещено: встроенная сортировка)."
    )


def test_reasons_of_several_tasks() -> None:
    outcomes = [
        done(1),
        done(2, passed=6),
        done(3, submitted=False, passed=0, total=0),
        done(4, error=True, passed=0),
        done(5, passed=7, forbidden=["библиотека heapq"]),
    ]
    assert draft_comment(outcomes) == (
        "Засчитано всё, кроме 2 (тесты 6 из 10), 3 (не сдана), "
        "4 (ошибка проверки), 5 (запрещено: библиотека heapq; тесты 7 из 10)."
    )


def test_nothing_counted() -> None:
    outcomes = [done(1, passed=0), done(2, submitted=False, passed=0, total=0)]
    assert draft_comment(outcomes) == (
        "Не засчитано ничего: 1 (тесты 0 из 10), 2 (не сдана)."
    )


def test_no_tasks() -> None:
    assert draft_comment([]) == ""
