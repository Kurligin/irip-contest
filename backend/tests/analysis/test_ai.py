import pytest

from app.analysis.ai import AiResult, Reason, detect_ai
from app.analysis.similarity import fingerprint
from app.analysis.thresholds import AI_MIN_FINGERPRINTS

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


# --- style: comments, docstrings, annotations ------------------------------

LONG_COMMENTS = (
    "# Считываем количество элементов массива из первой строки ввода программы\n"
    "n = int(input())\n"
    "# Считываем сами элементы массива и преобразуем их в целые числа сразу\n"
    "a = list(map(int, input().split()))\n"
    "# Выводим итоговую сумму всех элементов массива в стандартный поток вывода\n"
    "print(sum(a))\n"
)


def test_style_alone_raises_no_flag() -> None:
    # careful students comment too: one soft sign is listed, the flag stays down
    result = detect_ai("python", LONG_COMMENTS)
    assert result.level == "none"
    [reason] = result.reasons
    assert reason.kind == "style"
    assert reason.text == "Стиль: развёрнутые комментарии"
    assert reason.lines == (1, 3, 5)


def test_short_comments_are_none() -> None:
    source = "# ввод\nn = int(input())\n# сумма\ns = 0\n# вывод\nprint(s)\n"
    assert detect_ai("python", source) == NONE


def test_cpp_doxygen_is_style() -> None:
    source = (
        "#include <iostream>\n"
        "/**\n"
        " * Находит сумму всех элементов массива и возвращает результат вызывающему.\n"
        " * Используется простой линейный проход по массиву без лишней памяти.\n"
        " */\n"
        "int main() {\n"
        "    long long s = 0, x;\n"
        "    // Читаем числа до конца ввода и сразу добавляем каждое из них к сумме\n"
        "    while (std::cin >> x) s += x;\n"
        "    std::cout << s;\n"
        "}\n"
    )
    result = detect_ai("cpp", source)
    assert result.level == "none"
    assert kinds(result) == ["style"]


DOCSTRING = (
    "def total(a):\n"
    '    """Возвращает сумму."""\n'
    "    return sum(a)\n"
    "\n\n"
    "print(total(list(map(int, input().split()))))\n"
)


def test_docstring_alone() -> None:
    result = detect_ai("python", DOCSTRING)
    assert result.level == "none"
    assert result.reasons[0].text == "Стиль: докстринги"
    assert result.reasons[0].lines == (2,)


def test_annotations_alone() -> None:
    source = "def f(a: int) -> int:\n    return a\n\n\nprint(f(1))\n"
    result = detect_ai("python", source)
    assert result.level == "none"
    assert result.reasons[0].text == "Стиль: аннотации типов"


def test_style_counts_once() -> None:
    source = (
        "def total(a: list) -> int:\n"
        '    """Возвращает сумму."""\n'
        "    # Складываем все элементы массива встроенной функцией и возвращаем итог\n"
        "    return sum(a)\n"
        "\n\n" + LONG_COMMENTS
    )
    result = detect_ai("python", source)
    [reason] = result.reasons
    assert reason.text == "Стиль: развёрнутые комментарии, докстринги, аннотации типов"


def test_soft_strictness_leaves_style_out() -> None:
    assert detect_ai("python", LONG_COMMENTS + DOCSTRING, style=False) == NONE


def test_syntax_error_keeps_text_signals() -> None:
    source = (
        "# Считываем количество элементов массива из первой строки ввода программы\n"
        "n = int(input(\n"
        "# Считываем сами элементы массива и преобразуем их в целые числа сразу\n"
        "x\u00a0= 1\n"
        "# Выводим итоговую сумму всех элементов массива в стандартный поток вывода\n"
        "print(n\n"
    )
    result = detect_ai("python", source)
    assert result.level == "strong"
    assert kinds(result) == ["hidden_chars", "style"]


# --- hidden characters in comments and strings: a soft sign ------------------


def test_nbsp_in_comment_is_soft() -> None:
    result = detect_ai("python", "# сумма\u00a0в массиве\nprint(1)\n")
    assert result.level == "none"
    [reason] = result.reasons
    assert reason.kind == "hidden_text"
    assert reason.text == (
        "Скрытые символы в комментариях и строках: неразрывный пробел (U+00A0)"
    )
    assert reason.lines == (1,)


def test_nbsp_in_string_is_soft() -> None:
    assert kinds(detect_ai("python", 'print("12\u00a0см")\n')) == ["hidden_text"]


@pytest.mark.parametrize(
    "comment",
    [
        "# решение в\u00a0Python",
        "# до\u00a010\u00a0000",
        "# n\u00a0≤ 10^5",
        "# O(n\u00a0log n)",
        "# сумма\u200bв массиве",
    ],
)
def test_any_hidden_character_in_a_comment_is_soft(comment: str) -> None:
    result = detect_ai("python", comment + "\nprint(1)\n")
    assert result.level == "none"
    assert kinds(result) == ["hidden_text"]


def test_cpp_comment_is_soft() -> None:
    result = detect_ai("cpp", "// размер\u00a0— n\nint main() {}\n")
    assert kinds(result) == ["hidden_text"]


def test_nbsp_in_code_stays_strong() -> None:
    result = detect_ai("python", "x\u00a0= 1\n")
    assert result.level == "strong"
    assert kinds(result) == ["hidden_chars"]
    assert result.reasons[0].text.startswith("Скрытые символы в коде: ")


def test_hidden_text_and_style_are_weak() -> None:
    source = LONG_COMMENTS.replace("массива из", "массива\u00a0из")
    result = detect_ai("python", source)
    assert result.level == "weak"
    assert kinds(result) == ["hidden_text", "style"]


@pytest.mark.parametrize("lang", ["go", "java", "rust", "c"])
def test_other_languages_are_not_analyzed(lang: str) -> None:
    assert detect_ai(lang, "x\u00a0:= 1 // Считываем количество элементов\n") == NONE


# --- a library call's first argument by name ---------------------------------


def test_library_first_argument_by_name() -> None:
    source = "import pandas as pd\nrows = [1]\nframe = pd.DataFrame(data=rows)\n"
    result = detect_ai("python", source)
    assert result.level == "none"
    [reason] = result.reasons
    assert reason.kind == "named_args"
    assert reason.lines == (3,)


@pytest.mark.parametrize(
    "call",
    [
        "count(numbers=a, target=s)",
        "search(arr=a, target=s)",
        'print(*a, sep=" ")',
        "sorted(a, key=abs)",
        'pd.DataFrame(a, columns=["x"])',
    ],
)
def test_other_calls_are_fine(call: str) -> None:
    source = (
        "import pandas as pd\n"
        "def count(numbers, target):\n    return numbers.count(target)\n"
        "def search(arr, target):\n    return arr.index(target)\n"
        f"a = [1, 2]\ns = 1\nprint({call})\n"
    )
    assert detect_ai("python", source) == NONE


# --- match with the neural network's solution --------------------------------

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

# how a neural network tends to write it: a separate merge, main(), a guard for n = 0
STYLED = """def merge(left_part, right_part):
    merged = []
    li = ri = 0
    while li < len(left_part) and ri < len(right_part):
        if left_part[li] <= right_part[ri]:
            merged.append(left_part[li])
            li += 1
        else:
            merged.append(right_part[ri])
            ri += 1
    merged.extend(left_part[li:])
    merged.extend(right_part[ri:])
    return merged


def merge_sort(values):
    if len(values) <= 1:
        return values
    middle = len(values) // 2
    return merge(merge_sort(values[:middle]), merge_sort(values[middle:]))


def main():
    count = int(input())
    values = list(map(int, input().split())) if count > 0 else []
    print(*merge_sort(values))


if __name__ == "__main__":
    main()
"""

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

SUM = "print(sum(map(int, input().split())))\n"
# the reference of the task: what an honest standard solution looks like
BASE = fingerprint("python", MERGE)


def test_fixture_lengths_straddle_the_threshold() -> None:
    for source in (MERGE, STYLED, BINSEARCH):
        assert len(fingerprint("python", source)) >= AI_MIN_FINGERPRINTS
    assert len(fingerprint("python", SUM)) < AI_MIN_FINGERPRINTS


def test_copy_of_the_ai_solution_is_soft() -> None:
    result = detect_ai("python", STYLED, [STYLED], base=BASE)
    assert result.level == "none"
    [reason] = result.reasons
    assert reason.kind == "ai_match"
    assert reason.text == "Совпадение с решением нейросети: 100 %"
    assert reason.as_json() == {"text": reason.text}


def test_honest_standard_solution_does_not_match() -> None:
    # all it has is the base: nothing of its own to compare with the AI solution
    assert detect_ai("python", MERGE, [STYLED], base=BASE) == NONE


def test_short_match_is_ignored() -> None:
    # on simple tasks every solution looks alike: a match proves nothing
    assert detect_ai("python", SUM, [SUM]) == NONE


def test_different_solution_does_not_match() -> None:
    assert detect_ai("python", MERGE, [BINSEARCH]) == NONE


def test_best_of_several_solutions() -> None:
    result = detect_ai("python", STYLED, [BINSEARCH, STYLED], base=BASE)
    assert result.reasons[0].text.endswith(": 100 %")


DOCUMENTED = STYLED.replace(
    "def merge_sort(values):\n",
    'def merge_sort(values):\n    """Сортирует список слиянием."""\n',
)


def test_two_soft_signals_are_weak() -> None:
    result = detect_ai("python", DOCUMENTED, [STYLED], base=BASE)
    assert result.level == "weak"
    assert kinds(result) == ["style", "ai_match"]


def test_reasons_order() -> None:
    source = (
        "import pandas as pd\n"
        + DOCUMENTED.replace("count = int(input())", "count\u00a0= int(input())")
        + "# сортировка\u00a0в порядке неубывания\n"
        + "frame = pd.DataFrame(data=[1])\n"
    )
    result = detect_ai("python", source, [STYLED], base=BASE)
    assert result.level == "strong"
    assert kinds(result) == [
        "hidden_chars",
        "hidden_text",
        "style",
        "named_args",
        "ai_match",
    ]
