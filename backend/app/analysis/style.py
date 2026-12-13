"""The hand of a student: habits of naming, layout, comments and idioms, and how far a
new work is from the student's own past ones. A note for the teacher, not a verdict.

A work becomes about 25 numbers (`features`, kept in `analyses`). The distance is the
mean z of the numbers against the student's past works. The threshold needs no labels:
it is the 95th percentile of the distance of a past work from the other past works of
the same student, over the students of the course (`norm`).
"""

import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass
from math import sqrt
from statistics import fmean
from typing import Any

from pygments.lexers import get_lexer_by_name
from pygments.token import Comment, Name, Operator

from app.analysis.thresholds import (
    STYLE_MIN_PAST,
    STYLE_MIN_SAMPLE,
    STYLE_MIN_TOKENS,
    STYLE_QUANTILE,
)

# numbers of one work; None: the work has nothing to judge the habit by. Besides them
# "tokens" (the length of the code) and "names" (examples for the teacher)
Features = dict[str, Any]
_NOT_HABITS = ("tokens", "names")

# of the library, not of the student: no use as an example of his names
_LIBRARY = {
    *("std", "cin", "cout", "endl", "vector", "string", "map", "pair", "main", "ios"),
    *("ios_base", "sys", "math", "size_t", "sort", "sync_with_stdio"),
}
_MAX_NAMES = 8
_TRANSLIT = re.compile(r"sch|kh|zh|ya|yu|chast|razm|otv|kol|vrem|sered|nach")


def _share(part: float, whole: float) -> float | None:
    return part / whole if whole else None


def _share_of(items: Collection[str], test: Callable[[str], object]) -> float | None:
    return _share(sum(bool(test(item)) for item in items), len(items))


def features(lang: str, source: str) -> Features:
    lines = source.split("\n")
    filled = [line for line in lines if line.strip()]
    names: Counter[str] = Counter()
    own: Counter[str] = Counter()
    comments: list[str] = []
    tokens = ops = spaced = 0
    last = word = ""  # the character and the token before this one
    for kind, value in get_lexer_by_name(lang).get_tokens(source):
        code = value.strip()
        if kind in Comment and kind not in (Comment.Preproc, Comment.PreprocFile):
            comments.append(value)
        elif code:
            tokens += 1
            if kind in Name and kind not in Name.Builtin:
                names[value] += 1
                if word not in (".", "::", "->") and value not in _LIBRARY:
                    own[value[:20]] += 1
            elif kind in Operator and code not in ("::", ".", "->", "!", "~"):
                ops += 1
                spaced += last == " "
            word = code
        last = value[-1:] or last
    words = [len(re.sub(r"^[#/\s*]+", "", c).split()) for c in comments if c.strip()]
    letters = [c for c in "".join(comments).lower() if c.isalpha()]
    indents = [s[: len(s) - len(s.lstrip())] for s in filled if s[0] in " \t"]
    spaces = [len(i) for i in indents if i[0] == " "]
    quotes = source.count('"') + source.count("'")
    found: Features = {
        "tokens": tokens,
        "names": [name for name, _ in own.most_common(_MAX_NAMES)],
        "id_len": fmean(map(len, names)) if names else None,
        "id_short": _share_of(names, lambda n: len(n) <= 2),
        "id_snake": _share_of(names, lambda n: "_" in n.strip("_")),
        "id_camel": _share_of(names, lambda n: re.search(r"[a-z][A-Z]", n)),
        "id_translit": _share_of(names, _TRANSLIT.search),
        "indent_tab": _share_of(indents, lambda i: i[0] == "\t"),
        "indent_unit": min(spaces, default=None),
        "op_space": _share(spaced, ops),
        "comma_space": _share(source.count(", "), source.count(",")),
        "comment_ratio": len(comments) / max(len(filled), 1),
        "comment_words": fmean(words) if words else None,
        "comment_cyr": _share_of(letters, lambda c: "а" <= c <= "я"),
        "quote_double": _share(source.count('"'), quotes),
    }
    if lang == "python":
        return found | _python(source)
    return found | _cpp(source, lines)


def _python(source: str) -> Features:
    defs = source.count("def ")
    hints = re.findall(r"->|:\s*(?:int|str|list|dict|float|bool|None)\b", source)
    short = len(re.findall(r"[+-]= ?1\b", source))
    # \b keeps the search linear on one huge name
    long = len(re.findall(r"\b(\w+) ?= ?\1 ?[+-] ?1\b", source))
    star = 1.0 if "print(*" in source else 0.0 if ".join(" in source else None
    return {
        "py_docstrings": _share(source.count('"""') / 2, defs),
        "py_hints": _share(len(hints), defs),
        "py_guard": float("__name__" in source),
        "py_main": float(bool(re.search(r"^def \w+\(\)", source, re.M))),
        "py_aug": _share(short, short + long),
        "py_sys": float("sys.stdin" in source),
        "py_star": star,
    }


def _cpp(source: str, lines: list[str]) -> Features:
    braces = sum(line.strip() == "{" for line in lines)
    pre = len(re.findall(r"\+\+\w", source))
    steps = source.count("++") - source.count("stdc++")
    return {
        "cpp_std": float("std::" in source),
        "cpp_bits": float("bits/stdc++" in source),
        "cpp_endl": float("endl" in source),
        "cpp_allman": _share(braces, source.count("{")),
        "cpp_preinc": _share(pre, steps),
        "cpp_fastio": float("sync_with_stdio" in source),
        "cpp_cast": float("static_cast" in source),
        "cpp_auto": float("auto&" in source or "auto &" in source),
        "cpp_constref": float(bool(re.search(r"const (?:std::)?vector", source))),
        "cpp_ret0": float("return 0" in source),
    }


def long_enough(work: Features) -> bool:
    return work["tokens"] >= STYLE_MIN_TOKENS


@dataclass(frozen=True)
class Norm:
    """What is usual on the course: how much every habit differs between works, and the
    distance only one honest past work in twenty goes over."""

    spread: dict[str, float]
    threshold: float


def _sd(values: list[float]) -> float:
    mean = fmean(values)
    return sqrt(fmean([(v - mean) ** 2 for v in values]))


def _values(works: Iterable[Features], key: str) -> list[float]:
    return [w[key] for w in works if w.get(key) is not None]


def _shifts(
    work: Features, past: list[Features], spread: dict[str, float]
) -> dict[str, float]:
    """z of every habit seen in this work and in at least two past ones. The student's
    own spread is floored at a quarter of everyone's: a habit that never moved would
    make any change infinite."""
    found = {}
    for key, everyone in spread.items():
        values = _values(past, key)
        if work.get(key) is None or len(values) < 2:
            continue
        scale = sqrt(_sd(values) ** 2 + (0.25 * everyone) ** 2)
        found[key] = min(abs(work[key] - fmean(values)) / scale, 6.0)
    return found


def _distance(shifts: dict[str, float]) -> float:
    return fmean(shifts.values()) if shifts else 0.0


def norm(histories: Iterable[list[Features]]) -> Norm | None:
    """From the past works of the course's students, one list for each student.

    The threshold is taken over every "one past work against the rest of the same
    student's" of those with STYLE_MIN_PAST works or more. With fewer than
    STYLE_MIN_SAMPLE such distances the percentile is one or two accidental works:
    None then, and nobody on the course gets a conclusion."""
    histories = [works for works in histories if works]
    everyone = [work for works in histories for work in works]
    if not everyone:
        return None
    spread = {
        key: _sd(_values(everyone, key) or [0.0]) or 1e-3
        for key in everyone[0]
        if key not in _NOT_HABITS
    }
    distances = sorted(
        _distance(_shifts(work, works[:i] + works[i + 1 :], spread))
        for works in histories
        if len(works) >= STYLE_MIN_PAST
        for i, work in enumerate(works)
    )
    if len(distances) < STYLE_MIN_SAMPLE:
        return None
    return Norm(spread, distances[int(STYLE_QUANTILE * (len(distances) - 1))])


def compare(
    work: Features, past: list[Features], usual: Norm | None
) -> dict[str, Any] | None:
    """The `style` of the report; None when the work itself is too short to judge."""
    if not long_enough(work):
        return None
    state, reasons = "few", []
    if len(past) >= STYLE_MIN_PAST and usual is not None:
        shifts = _shifts(work, past, usual.spread)
        state = "changed" if _distance(shifts) > usual.threshold else "usual"
        if state == "changed":
            reasons = _reasons(work, past, shifts)
    return {"state": state, "works": len(past), "reasons": reasons}


# --- the same in words --------------------------------------------------------


def _grade(*steps: tuple[float, str], top: str) -> Callable[[float], str]:
    """The word of the first step the value is below."""
    return lambda v: next((word for limit, word in steps if v < limit), top)


_often = _grade((0.05, "нет"), (0.4, "редко"), (0.8, "часто"), top="есть")
_length = _grade((3, "короткие"), (5, "средней длины"), top="длинные")


def _spaces(count: float) -> str:
    n = round(count)
    return f"{n} {'пробел' if n == 1 else 'пробела' if n < 5 else 'пробелов'}"


# habit -> (what it is, its value in words); of equal shifts the upper one goes first.
# Names and indents are put in words by `_names` and `_indent`, from several numbers
_WORDS: dict[str, tuple[str, Callable[[float], str] | None]] = {
    "id_len": ("Имена", None),
    "id_short": ("Имена", None),
    "comment_ratio": (
        "Комментарии",
        _grade((0.03, "почти нет"), (0.15, "редкие"), top="частые"),
    ),
    "comment_cyr": ("Язык комментариев", _grade((0.5, "английский"), top="русский")),
    "comment_words": (
        "Длина комментариев",
        _grade((3, "одно-два слова"), (6, "несколько слов"), top="целые фразы"),
    ),
    "id_translit": ("Русские слова латиницей в именах", _often),
    "id_snake": ("Имена с подчёркиванием", _often),
    "id_camel": ("Имена вида maxValue", _often),
    "indent_tab": ("Отступы", None),
    "indent_unit": ("Отступы", None),
    "op_space": ("Пробелы вокруг знаков", _often),
    "comma_space": ("Пробел после запятой", _often),
    "quote_double": (
        "Кавычки",
        _grade((0.3, "одинарные"), (0.7, "разные"), top="двойные"),
    ),
    "py_docstrings": ("Описания функций в тройных кавычках", _often),
    "py_hints": ("Типы в заголовках функций", _often),
    "py_guard": ("Запуск через if __name__", _often),
    "py_main": ("Решение внутри функции без параметров", _often),
    "py_sys": ("Чтение через sys.stdin", _often),
    "py_star": ("Вывод списка", _grade((0.5, "через join"), top="через print(*...)")),
    "py_aug": ("Запись i += 1 вместо i = i + 1", _often),
    "cpp_allman": ("Фигурная скобка с новой строки", _often),
    "cpp_std": ("Приставка std:: перед именами", _often),
    "cpp_bits": ("Заголовок bits/stdc++.h", _often),
    "cpp_endl": ("Перевод строки через endl", _often),
    "cpp_preinc": ("Запись ++i вместо i++", _often),
    "cpp_auto": ("Перебор через auto&", _often),
    "cpp_cast": ("Приведение через static_cast", _often),
    "cpp_constref": ("Параметры const vector", _often),
    "cpp_fastio": ("Ускорение ввода sync_with_stdio", _often),
    "cpp_ret0": ("Строка return 0", _often),
}


def _names(works: list[Features]) -> str:
    """Short or long, with the most frequent names of that length."""
    counts = Counter(name for work in works for name in work["names"])
    frequent = [name for name, _ in counts.most_common()]
    if not frequent:
        return ""
    word = _length(fmean(map(len, frequent)))
    examples = [name for name in frequent if _length(len(name)) == word][:2]
    return f"{word} ({', '.join(examples)})" if examples else word


def _indent(works: list[Features]) -> str:
    if fmean(_values(works, "indent_tab") or [0.0]) >= 0.5:
        return "табуляция"
    return _spaces(fmean(_values(works, "indent_unit") or [0.0]))


def _in_words(key: str, works: list[Features]) -> str:
    word = _WORDS[key][1]
    if word is not None:
        return word(fmean(_values(works, key)))
    return _names(works) if key.startswith("id_") else _indent(works)


def _reasons(
    work: Features, past: list[Features], shifts: dict[str, float]
) -> list[dict[str, str]]:
    """Two to four habits that moved most, in words. One that sounds the same then and
    now is left out: the teacher would see no difference."""
    found: dict[str, dict[str, str]] = {}
    for key in sorted((k for k in _WORDS if k in shifts), key=lambda k: -shifts[k]):
        if len(found) == 4 or (len(found) >= 2 and shifts[key] < 1):
            break
        title = _WORDS[key][0]
        usual, now = _in_words(key, past), _in_words(key, [work])
        # "короткие (i, n)" and "короткие (a, k)" are the same, the examples aside
        if title not in found and usual.split(" (")[0] != now.split(" (")[0]:
            found[title] = {"title": title, "usual": usual, "now": now}
    return list(found.values())
