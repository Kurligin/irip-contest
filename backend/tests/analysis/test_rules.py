from typing import Any

from app.analysis.rules import Finding, check_rules


def rules(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "forbidden": [],
        "passed_topics": None,
        "required_method": None,
        "forbidden_libs": [],
    }
    return base | changes


def brief(findings: list[Finding]) -> list[tuple[str, str, int]]:
    return [(f.kind, f.construct, f.line) for f in findings]


def test_forbidden_reported_with_line() -> None:
    source = "a = list(map(int, input().split()))\nprint(*sorted(a))\n"
    findings = check_rules(
        "python", source, rules(forbidden=["builtin_sort"]), "normal"
    )
    assert brief(findings) == [("forbidden", "builtin_sort", 2)]
    assert "сортировка" in findings[0].text


def test_forbidden_open_id() -> None:
    source = "a = [3, 1]\nprint(max(a))\n"
    findings = check_rules("python", source, rules(forbidden=["call:max"]), "normal")
    assert brief(findings) == [("forbidden", "call:max", 2)]
    assert "max" in findings[0].text


def test_not_passed_topics() -> None:
    source = """\
def read():
    return int(input())


n = read()
while n > 0:
    n -= 1
print(n)
"""
    passed = rules(passed_topics=["loop_for", "function"])
    findings = check_rules("python", source, passed, "normal")
    assert brief(findings) == [("not_passed", "loop_while", 6)]
    assert "while" in findings[0].text


def test_forbidden_not_reported_again_as_not_passed() -> None:
    source = "print(sorted([2, 1]))\n"
    both = rules(forbidden=["builtin_sort"], passed_topics=[])
    findings = check_rules("python", source, both, "normal")
    assert brief(findings) == [("forbidden", "builtin_sort", 1)]


def test_forbidden_lib() -> None:
    source = """\
import heapq
from heapq import heappop
h = []
heapq.heappush(h, 1)
print(heappop(h))
"""
    findings = check_rules("python", source, rules(forbidden_libs=["heapq"]), "normal")
    assert brief(findings) == [
        ("forbidden", "import:heapq", 1),
        ("forbidden", "import:heapq", 2),
    ]
    assert "heapq" in findings[0].text


def test_forbidden_lib_covers_submodules_only() -> None:
    source = "import os.path\nimport osmium\n"
    findings = check_rules("python", source, rules(forbidden_libs=["os"]), "normal")
    assert brief(findings) == [("forbidden", "import:os.path", 1)]


def test_forbidden_lib_cpp_include() -> None:
    source = "#include <algorithm>\nint main() { return 0; }\n"
    libs = rules(forbidden_libs=["algorithm"])
    findings = check_rules("cpp", source, libs, "normal")
    assert brief(findings) == [("forbidden", "import:algorithm", 1)]


def test_formatting_only_when_strict() -> None:
    long_line = "x = " + "1 + " * 40 + "1"
    source = f"if True:\n    a = 1\n\tb = 2\n{long_line}\n"
    assert len(long_line) > 120
    for strictness in ("soft", "normal"):
        assert check_rules("python", source, rules(), strictness) == []
    findings = check_rules("python", source, rules(), "strict")
    assert brief(findings) == [
        ("formatting", "mixed_indent", 3),
        ("formatting", "long_line", 4),
    ]
    assert all(f.text for f in findings)


def test_mixed_indent_inside_one_line() -> None:
    source = "int main() {\n \treturn 0;\n}\n"
    findings = check_rules("cpp", source, rules(), "strict")
    assert brief(findings) == [("formatting", "mixed_indent", 2)]


def test_line_of_exactly_120_is_fine() -> None:
    source = "#" * 120 + "\n"
    assert check_rules("python", source, rules(), "strict") == []


def test_syntax_error_still_checks_formatting() -> None:
    source = "def f(:\n" + "#" * 121 + "\n"
    findings = check_rules("python", source, rules(forbidden=["function"]), "strict")
    assert brief(findings) == [("formatting", "long_line", 2)]


def test_other_language_only_formatting() -> None:
    source = "package main\nfunc main() { for {} }\n"
    findings = check_rules("go", source, rules(forbidden=["loop_for"]), "strict")
    assert findings == []


def test_required_method_ignored() -> None:
    source = "print(sum(map(int, input().split())))\n"
    method = rules(required_method="бинарный поиск")
    assert check_rules("python", source, method, "strict") == []
