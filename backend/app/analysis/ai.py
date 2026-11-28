"""Signs that a work was written by a neural network, each with a reason the teacher can
check: what was found and on which lines.

The level is a hint for the teacher, not a verdict:
- strong: hidden characters in the code itself (outside comments and strings);
- weak: two or more soft signs;
- none: one soft sign or nothing; the sign is still listed for the work screen.
Soft signs: hidden characters in comments and strings, style, a library call's first
argument by name, a match with the neural network's solution. Only Python and C++.
"""

import ast
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pygments.token import Comment, String

from app.analysis.similarity import _lexer, fingerprint, similarity
from app.analysis.thresholds import (
    AI_MIN_DISTINCT,
    AI_MIN_FINGERPRINTS,
    AI_SIMILAR,
    STATEMENT_WINDOW,
    STYLE_COMMENT_RATIO,
    STYLE_LONG_COMMENT_WORDS,
    STYLE_LONG_COMMENTS_MIN,
)

Level = Literal["none", "weak", "strong"]

# hidden character -> its name in the reason; BOM (U+FEFF) is left out on purpose:
# Notepad and gluing files on Windows put it there, neural networks do not
HIDDEN = {
    "\u00a0": "неразрывный пробел",
    "\u202f": "узкий неразрывный пробел",
    **{chr(c): "типографский пробел" for c in range(0x2000, 0x200B)},
    "\u205f": "типографский пробел",
    "\u200b": "пробел нулевой ширины",
    "\u200c": "невидимый соединитель",
    "\u200d": "невидимый соединитель",
    "\u2060": "невидимый соединитель",
    "\u00ad": "мягкий перенос",
}
AS_SPACES = {ord(char): " " for char in [*HIDDEN, chr(0xFEFF)]}
NEWLINE = chr(10)
# the only languages the signs are made for
AI_LANGS = ("python", "cpp")
# library calls whose first parameter people pass positionally; neural networks like
# to name it: DataFrame(data=rows). The student's own functions are left alone
FIRST_BY_NAME = {"DataFrame": "data", "Series": "data", "array": "object"}
NAMED_ARGS_TEXT = "Первый аргумент библиотечной функции передан по имени"
MAX_LINES_IN_LABEL = 5


@dataclass(frozen=True)
class Reason:
    kind: str  # hidden_chars, typography, style, named_args, ai_match
    text: str
    lines: tuple[int, ...] = ()

    def as_json(self) -> dict[str, Any]:
        """As the work screen expects it: text and a link to the first line."""
        if not self.lines:
            return {"text": self.text}
        return {
            "text": self.text,
            "ref": {"line": self.lines[0], "label": _label(self.lines)},
        }


@dataclass(frozen=True)
class AiResult:
    level: Level
    reasons: list[Reason]


def _label(lines: tuple[int, ...]) -> str:
    if len(lines) == 1:
        return f"строка {lines[0]}"
    if list(lines) == list(range(lines[0], lines[-1] + 1)):
        return f"строки {lines[0]}–{lines[-1]}"
    shown = ", ".join(map(str, lines[:MAX_LINES_IN_LABEL]))
    rest = len(lines) - MAX_LINES_IN_LABEL
    return f"строки {shown}" + (f" и ещё {rest}" if rest > 0 else "")


def _line_of(source: str, index: int) -> int:
    return source.count("\n", 0, index) + 1


def _from_statement(source: str, index: int, statement: str) -> bool:
    """The character came with text copied from the statement: the longest fragment
    around it (within the line) that the statement contains has STATEMENT_WINDOW
    characters besides it."""
    if not statement:
        return False
    start = max(source.rfind("\n", 0, index) + 1, index - STATEMENT_WINDOW)
    end = source.find("\n", index)
    end = min(len(source) if end == -1 else end, index + STATEMENT_WINDOW + 1)
    left, right = index, index + 1
    while left > start and source[left - 1 : right] in statement:
        left -= 1
    while right < end and source[left : right + 1] in statement:
        right += 1
    if source[left:right] not in statement:
        return False
    return right - left - 1 >= STATEMENT_WINDOW


def _text_spans(lang: str, source: str) -> list[tuple[int, int]]:
    """Where comments and string literals are."""
    spans = []
    for index, token, value in _lexer(lang, source).get_tokens_unprocessed(source):
        if (token in Comment and token not in Comment.Preproc) or token in String:
            spans.append((index, index + len(value)))
    return spans


def _hidden_reason(kind: str, title: str, found: dict[str, set[int]]) -> Reason | None:
    if not found:
        return None
    lines = sorted(set().union(*found.values()))
    return Reason(kind, f"{title}: " + ", ".join(found), tuple(lines))


def _invisible(
    lang: str, source: str, statement: str
) -> tuple[Reason | None, Reason | None]:
    """Hidden characters in the code itself (a strong sign) and in comments and
    strings (a soft one: Word and copied text put them there too)."""
    code: dict[str, set[int]] = {}  # "name (U+XXXX)" -> lines, by first appearance
    text: dict[str, set[int]] = {}
    spans: list[tuple[int, int]] | None = None
    for index, char in enumerate(source):
        if char not in HIDDEN or _from_statement(source, index, statement):
            continue
        spans = _text_spans(lang, source) if spans is None else spans
        inside = any(start <= index < end for start, end in spans)
        name = f"{HIDDEN[char]} (U+{ord(char):04X})"
        (text if inside else code).setdefault(name, set()).add(_line_of(source, index))
    return (
        _hidden_reason("hidden_chars", "Скрытые символы в коде", code),
        _hidden_reason("hidden_text", "Скрытые символы в комментариях и строках", text),
    )


COMMENT_MARKS = re.compile(r"^[\s/*#!<]+|[\s/*]+$")


def _comments(lang: str, source: str) -> tuple[list[int], int]:
    """Lines with a comment (a block takes all its lines) and how many comment lines
    are long. Preprocessor lines (#include) are code, not comments."""
    lines: list[int] = []
    long = 0
    for index, token, value in _lexer(lang, source).get_tokens_unprocessed(source):
        if token not in Comment or token in Comment.Preproc:
            continue
        first = _line_of(source, index)
        for offset, part in enumerate(value.split(NEWLINE)):
            if not part.strip():
                continue
            lines.append(first + offset)
            if len(COMMENT_MARKS.sub("", part).split()) >= STYLE_LONG_COMMENT_WORDS:
                long += 1
    return sorted(set(lines)), long


def _python_tree(lang: str, source: str) -> ast.AST | None:
    """The syntax tree; hidden characters become plain spaces first, since Python
    rejects them in code and the other signs would be lost (lines stay the same)."""
    if lang != "python":
        return None
    try:
        return ast.parse(source.translate(AS_SPACES))
    except (SyntaxError, ValueError, RecursionError):
        return None


def _docstrings_and_annotations(tree: ast.AST) -> tuple[list[int], list[int]]:
    docs: list[int] = []
    notes: list[int] = []
    for node in ast.walk(tree):
        if isinstance(
            node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
        ) and ast.get_docstring(node, clean=False):
            first = node.body[0]
            docs += range(first.lineno, (first.end_lineno or first.lineno) + 1)
        if isinstance(node, ast.arg) and node.annotation:
            notes.append(node.annotation.lineno)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.returns:
            notes.append(node.returns.lineno)
        if isinstance(node, ast.AnnAssign):
            notes.append(node.lineno)
    return docs, notes


def _style(lang: str, source: str, tree: ast.AST | None) -> Reason | None:
    """Comments, docstrings and type annotations go together, so they are one sign."""
    parts: list[str] = []
    lines: set[int] = set()
    comment_lines, long = _comments(lang, source)
    filled = sum(1 for line in source.splitlines() if line.strip())
    if (
        filled
        and len(comment_lines) / filled >= STYLE_COMMENT_RATIO
        and long >= STYLE_LONG_COMMENTS_MIN
    ):
        parts.append("развёрнутые комментарии")
        lines.update(comment_lines)
    if tree is not None:
        docs, notes = _docstrings_and_annotations(tree)
        if docs:
            parts.append("докстринги")
            lines.update(docs)
        if notes:
            parts.append("аннотации типов")
            lines.update(notes)
    if not parts:
        return None
    return Reason("style", "Стиль: " + ", ".join(parts), tuple(sorted(lines)))


def _call_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _named_args(tree: ast.AST | None) -> Reason | None:
    """A library call whose first parameter is passed by name with nothing before it:
    pd.DataFrame(data=rows). Calls of the student's own functions are not checked:
    naming their arguments is ordinary careful code."""
    if tree is None:
        return None
    lines = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or node.args:
            continue
        first = FIRST_BY_NAME.get(_call_name(node) or "")
        if first and any(k.arg == first for k in node.keywords):
            lines.add(node.lineno)
    if not lines:
        return None
    return Reason("named_args", NAMED_ARGS_TEXT, tuple(sorted(lines)))


def _ai_match(
    lang: str, source: str, ai_solutions: Sequence[str], base: frozenset[int]
) -> Reason | None:
    """The best match with the neural network's solutions for the task, after taking
    away the base (the reference and code most works share): what is left is what
    this solution has of its own. Short solutions are not compared at all."""
    work = fingerprint(lang, source)
    if len(work) < AI_MIN_FINGERPRINTS:
        return None
    own = work - base
    best = 0.0
    for solution in ai_solutions:
        theirs = fingerprint(lang, solution)
        rest = theirs - base
        if (
            len(theirs) >= AI_MIN_FINGERPRINTS
            and min(len(own), len(rest)) >= AI_MIN_DISTINCT
        ):
            best = max(best, similarity(own, rest))
    if best < AI_SIMILAR:
        return None
    return Reason("ai_match", f"Совпадение с решением нейросети: {round(100 * best)} %")


def detect_ai(
    lang: str,
    source: str,
    ai_solutions: Sequence[str] = (),
    statement: str = "",
    base: frozenset[int] = frozenset(),
    style: bool = True,
) -> AiResult:
    """Suspicion of a neural network in one work. `statement` is the task statement
    with its examples: hidden characters copied from it do not count. `base` are the
    fingerprints of the reference and of code most works share. `style=False` (soft
    strictness) leaves the style out."""
    if lang not in AI_LANGS:
        return AiResult("none", [])
    tree = _python_tree(lang, source)
    hidden, in_text = _invisible(lang, source, statement)
    found = [
        in_text,
        _style(lang, source, tree) if style else None,
        _named_args(tree),
        _ai_match(lang, source, ai_solutions, base),
    ]
    soft = [r for r in found if r]
    reasons = [hidden, *soft] if hidden else soft
    if hidden:
        level: Level = "strong"
    else:
        level = "weak" if len(soft) >= 2 else "none"
    return AiResult(level, reasons)
