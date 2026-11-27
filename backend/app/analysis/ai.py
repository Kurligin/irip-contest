"""Signs that a work was written by a neural network, each with a reason the teacher can
check: what was found and on which lines.

The level is a hint for the teacher, not a verdict. Hidden characters alone give a
strong suspicion: people do not type them in code.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.analysis.thresholds import STATEMENT_WINDOW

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


def _hidden_chars(source: str, statement: str) -> Reason | None:
    names: dict[str, None] = {}  # ordered set: "name (U+XXXX)" by first appearance
    lines: set[int] = set()
    for index, char in enumerate(source):
        if char not in HIDDEN or _from_statement(source, index, statement):
            continue
        names[f"{HIDDEN[char]} (U+{ord(char):04X})"] = None
        lines.add(_line_of(source, index))
    if not names:
        return None
    return Reason(
        "hidden_chars", "Скрытые символы: " + ", ".join(names), tuple(sorted(lines))
    )


def detect_ai(
    lang: str, source: str, ai_solutions: Sequence[str] = (), statement: str = ""
) -> AiResult:
    """Suspicion of a neural network in one work. `statement` is the task statement
    with its examples: hidden characters copied from it do not count."""
    hidden = _hidden_chars(source, statement)
    reasons = [hidden] if hidden else []
    return AiResult("strong" if hidden else "none", reasons)
