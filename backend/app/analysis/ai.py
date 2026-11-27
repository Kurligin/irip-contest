"""Signs that a work was written by a neural network, each with a reason the teacher can
check: what was found and on which lines.

The level is a hint for the teacher, not a verdict. Hidden characters alone give a
strong suspicion: people do not type them in code.
"""

import ast
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pygments.token import Comment, String

from app.analysis.similarity import _lexer, fingerprint, similarity
from app.analysis.thresholds import (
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
# inside Russian text these are typography, as Word puts them; zero-width ones never are
TYPOGRAPHY = {"\u00a0", "\u202f", "\u00ad"}
RUSSIAN_NEXT = re.compile("[А-Яа-яЁё—–]")
TYPOGRAPHY_TEXT = "Типографика в русском тексте: неразрывные пробелы, как ставит Word"
AS_SPACES = {ord(char): " " for char in [*HIDDEN, "\ufeff"]}
NAMED_ARGS_TEXT = "Аргументы своих функций переданы по именам"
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
    """Where comments and string literals are: Russian text lives there."""
    spans = []
    for index, token, value in _lexer(lang, source).get_tokens_unprocessed(source):
        if (token in Comment and token not in Comment.Preproc) or token in String:
            spans.append((index, index + len(value)))
    return spans


def _word_typography(source: str, index: int, spans: list[tuple[int, int]]) -> bool:
    """A non-breaking space or soft hyphen inside Russian text of a comment or string:
    after a letter or digit, before a Russian letter or a dash. Word puts them there
    too, so it is only a soft sign."""
    if source[index] not in TYPOGRAPHY or not 0 < index < len(source) - 1:
        return False
    if not source[index - 1].isalnum() or not RUSSIAN_NEXT.match(source[index + 1]):
        return False
    return any(start <= index < end for start, end in spans)


def _invisible(
    lang: str, source: str, statement: str
) -> tuple[Reason | None, Reason | None]:
    """Hidden characters (a strong sign) and Word-like typography (a soft one)."""
    names: dict[str, None] = {}  # ordered set: "name (U+XXXX)" by first appearance
    lines: set[int] = set()
    typography: set[int] = set()
    spans: list[tuple[int, int]] | None = None
    for index, char in enumerate(source):
        if char not in HIDDEN or _from_statement(source, index, statement):
            continue
        if char in TYPOGRAPHY:
            spans = _text_spans(lang, source) if spans is None else spans
            if _word_typography(source, index, spans):
                typography.add(_line_of(source, index))
                continue
        names[f"{HIDDEN[char]} (U+{ord(char):04X})"] = None
        lines.add(_line_of(source, index))
    hidden = None
    if names:
        text = "Скрытые символы: " + ", ".join(names)
        hidden = Reason("hidden_chars", text, tuple(sorted(lines)))
    word = None
    if typography:
        word = Reason("typography", TYPOGRAPHY_TEXT, tuple(sorted(typography)))
    return hidden, word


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
        for offset, part in enumerate(value.split("\n")):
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


def _named_args(tree: ast.AST | None) -> Reason | None:
    """Calls of the file's own functions with every argument by name, in the order of
    the parameters: count(numbers=a, target=s). Library calls are left alone, their
    signatures are unknown and print(..., sep=" ") is ordinary code."""
    if tree is None:
        return None
    params = {
        node.name: [a.arg for a in node.args.posonlyargs + node.args.args]
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    }
    lines = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)):
            continue
        names = [k.arg for k in node.keywords]
        own = params.get(node.func.id)
        if (
            own is not None
            and not node.args
            and len(names) >= 2
            and None not in names
            and names == own[: len(names)]
        ):
            lines.add(node.lineno)
    if not lines:
        return None
    return Reason("named_args", NAMED_ARGS_TEXT, tuple(sorted(lines)))


def _ai_match(lang: str, source: str, ai_solutions: Sequence[str]) -> Reason | None:
    """The best match with the neural network's solutions for the task, counted only
    when both are long enough: on simple tasks every solution looks alike."""
    work = fingerprint(lang, source)
    if len(work) < AI_MIN_FINGERPRINTS:
        return None
    best = 0.0
    for solution in ai_solutions:
        theirs = fingerprint(lang, solution)
        if len(theirs) >= AI_MIN_FINGERPRINTS:
            best = max(best, similarity(work, theirs))
    if best < AI_SIMILAR:
        return None
    return Reason("ai_match", f"Совпадение с решением нейросети: {round(100 * best)} %")


def detect_ai(
    lang: str, source: str, ai_solutions: Sequence[str] = (), statement: str = ""
) -> AiResult:
    """Suspicion of a neural network in one work. `statement` is the task statement
    with its examples: hidden characters copied from it do not count."""
    tree = _python_tree(lang, source)
    hidden, typography = _invisible(lang, source, statement)
    found = [
        typography,
        _style(lang, source, tree),
        _named_args(tree),
        _ai_match(lang, source, ai_solutions),
    ]
    soft = [r for r in found if r]
    reasons = [hidden, *soft] if hidden else soft
    if hidden or len(soft) >= 2:
        level: Level = "strong"
    else:
        level = "weak" if soft else "none"
    return AiResult(level, reasons)
