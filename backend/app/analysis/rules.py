"""Teacher's rules checked against the constructs of a submission.

rules = {"forbidden": [...], "passed_topics": None | [...],
         "required_method": None | str, "forbidden_libs": [...]}
required_method is not checked here: a neural network does it.
"""

from dataclasses import dataclass
from typing import Any, Literal

from app.analysis.constructs import CATALOG, Construct, detect_constructs

MAX_LINE = 120


@dataclass(frozen=True)
class Finding:
    kind: Literal["forbidden", "not_passed", "formatting"]
    construct: str
    line: int
    text: str


def _label(construct_id: str) -> str:
    if construct_id.startswith("call:"):
        return f"вызов {construct_id[5:]}"
    if construct_id.startswith("import:"):
        return f"библиотека {construct_id[7:]}"
    return CATALOG.get(construct_id, construct_id)


def _from_lib(construct_id: str, libs: list[str]) -> bool:
    if not construct_id.startswith("import:"):
        return False
    module = construct_id[7:]
    return any(module == lib or module.startswith(lib + ".") for lib in libs)


def _constructs(lang: str, source: str) -> list[Construct]:
    if lang == "python" or lang == "cpp":
        return detect_constructs(lang, source)
    return []


def _formatting(source: str) -> list[Finding]:
    findings: list[Finding] = []
    file_indent: str | None = None
    for number, line in enumerate(source.split("\n"), start=1):
        line = line.rstrip("\r")
        indent = line[: len(line) - len(line.lstrip(" \t"))]
        if line.strip() and indent:
            # tabs and spaces in one indent, or not the way the file began
            both = "\t" in indent and " " in indent
            if both or (file_indent is not None and indent[0] != file_indent):
                text = "Табы и пробелы в отступах вперемешку"
                findings.append(Finding("formatting", "mixed_indent", number, text))
            elif file_indent is None:
                file_indent = indent[0]
        if len(line) > MAX_LINE:
            text = f"Строка длиннее {MAX_LINE} символов ({len(line)})"
            findings.append(Finding("formatting", "long_line", number, text))
    return findings


def check_rules(
    lang: str, source: str, rules: dict[str, Any], strictness: str
) -> list[Finding]:
    forbidden = set(rules.get("forbidden") or [])
    libs = list(rules.get("forbidden_libs") or [])
    passed = rules.get("passed_topics")
    findings: list[Finding] = []
    for c in _constructs(lang, source):
        if c.id in forbidden or _from_lib(c.id, libs):
            text = f"Запрещено: {_label(c.id)}"
            findings.append(Finding("forbidden", c.id, c.line, text))
        elif passed is not None and c.id in CATALOG and c.id not in passed:
            text = f"Тема ещё не пройдена: {_label(c.id)}"
            findings.append(Finding("not_passed", c.id, c.line, text))
    if strictness == "strict":
        findings += _formatting(source)
    return sorted(findings, key=lambda f: (f.line, f.kind, f.construct))
