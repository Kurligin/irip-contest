import pytest

from app.analysis.ai import AiResult, Reason, detect_ai

NONE = AiResult("none", [])


def kinds(result: AiResult) -> list[str]:
    return [r.kind for r in result.reasons]


# --- hidden characters -----------------------------------------------------


def test_nbsp_is_strong() -> None:
    result = detect_ai("python", "a = 1\nb\u00a0= 2\n")
    assert result.level == "strong"
    [reason] = result.reasons
    assert reason.kind == "hidden_chars"
    assert reason.lines == (2,)
    assert "неразрывный пробел (U+00A0)" in reason.text


@pytest.mark.parametrize("source", ["\ufeffprint(1)\n", "print(1)\n\ufeffprint(2)\n"])
def test_bom_is_never_hidden(source: str) -> None:
    # Notepad and gluing files on Windows put it there, neural networks do not
    assert detect_ai("python", source) == NONE


def test_kinds_listed_once_in_order() -> None:
    result = detect_ai("python", "x\u200b=1\ny\u00a0=2\nz\u200b=3\n")
    [reason] = result.reasons
    assert "пробел нулевой ширины (U+200B), неразрывный пробел (U+00A0)" in reason.text
    assert reason.text.count("U+200B") == 1
    assert reason.lines == (1, 2, 3)


def test_crlf_lines() -> None:
    result = detect_ai("python", "a = 1\r\nb = 2\r\nc\u00a0= 3\r\n")
    assert result.reasons[0].lines == (3,)


@pytest.mark.parametrize(
    "source", ["", "   \n", "print(sum(map(int, input().split())))\n"]
)
def test_clean_and_empty_code_is_none(source: str) -> None:
    assert detect_ai("python", source) == NONE


STATEMENT = "Выведите строку «Ответ:\u00a042» без кавычек."


def test_fragment_from_statement_is_excluded() -> None:
    # copied from the Moodle statement together with its &nbsp;
    source = 'print("Ответ:\u00a042")\n'
    assert detect_ai("python", source, statement=STATEMENT) == NONE


def test_statement_does_not_excuse_other_places() -> None:
    source = 'x\u00a0= 1\nprint("Ответ:\u00a042")\n'
    result = detect_ai("python", source, statement=STATEMENT)
    assert result.level == "strong"
    assert result.reasons[0].lines == (1,)


# --- reasons as JSON for the work screen ------------------------------------


@pytest.mark.parametrize(
    ("lines", "label"),
    [
        ((7,), "строка 7"),
        ((4, 5, 6), "строки 4–6"),
        ((2, 5), "строки 2, 5"),
        ((1, 3, 5, 7, 9, 11, 13), "строки 1, 3, 5, 7, 9 и ещё 2"),
    ],
)
def test_reason_json_labels(lines: tuple[int, ...], label: str) -> None:
    assert Reason("style", "t", lines).as_json() == {
        "text": "t",
        "ref": {"line": lines[0], "label": label},
    }


def test_reason_json_without_lines() -> None:
    assert Reason("ai_match", "t").as_json() == {"text": "t"}
