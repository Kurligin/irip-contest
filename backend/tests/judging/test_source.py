import json
import time

from app.judging.source import decode_source, lang_from_filename, notebook_to_script


def test_cp1251() -> None:
    assert decode_source("// привет".encode("cp1251")) == "// привет"


def test_utf8_bom() -> None:
    assert decode_source(b"\xef\xbb\xbfprint(1)") == "print(1)"


def test_utf8_plain() -> None:
    assert decode_source("# привет".encode()) == "# привет"


def test_ipynb_drops_magics() -> None:
    nb = {
        "cells": [
            {"cell_type": "markdown", "source": ["# Task\n", "text"]},
            {"cell_type": "code", "source": ["%matplotlib inline\n", "x=int(input())"]},
            {"cell_type": "code", "source": ["!pip install numpy\n", "print(x)"]},
        ]
    }
    assert notebook_to_script(json.dumps(nb)) == "x=int(input())\n\nprint(x)"


def test_ipynb_source_as_string() -> None:
    nb = {"cells": [{"cell_type": "code", "source": "a=1\n%time a\nb=2"}]}
    assert notebook_to_script(json.dumps(nb)) == "a=1\nb=2"


def test_lang_from_filename() -> None:
    assert lang_from_filename("sol.CPP") == "cpp"
    assert lang_from_filename("a.cc") == "cpp"
    assert lang_from_filename("a.cxx") == "cpp"
    assert lang_from_filename("a.py") == "python"
    assert lang_from_filename("work.ipynb") == "python"
    assert lang_from_filename("a.c") == "c"
    assert lang_from_filename("a.go") == "go"
    assert lang_from_filename("a.rs") is None  # Rust left with Judge0
    assert lang_from_filename("Main.java") == "java"
    assert lang_from_filename("a.txt") is None
    assert lang_from_filename("Makefile") is None


def _nb(*sources: str) -> str:
    return json.dumps({"cells": [{"cell_type": "code", "source": s} for s in sources]})


def test_utf16_le_bom() -> None:
    assert decode_source("print('привет')".encode("utf-16")) == "print('привет')"
    assert decode_source(b"\xff\xfe" + "x=1".encode("utf-16-le")) == "x=1"


def test_utf16_be_bom() -> None:
    assert decode_source(b"\xfe\xff" + "x=1".encode("utf-16-be")) == "x=1"


def test_nul_bytes_removed() -> None:
    assert decode_source(b"a=1\x00\nb=2") == "a=1\nb=2"
    assert decode_source("// привет\x00".encode("cp1251")) == "// привет"


def test_ipynb_keeps_modulo_continuation() -> None:
    assert notebook_to_script(_nb("x = (10\n% MOD)")) == "x = (10\n% MOD)"


def test_ipynb_keeps_lines_inside_multiline_string() -> None:
    code = 's = """\n!not a shell\n%not magic\n"""'
    assert notebook_to_script(_nb(code)) == code


def test_ipynb_indented_magic_becomes_pass() -> None:
    script = notebook_to_script(_nb("if True:\n    !pip install x\nprint(1)"))
    assert script == "if True:\n    pass\nprint(1)"
    compile(script, "<nb>", "exec")


def test_ipynb_drops_cell_magic_cell() -> None:
    assert notebook_to_script(_nb("%%bash\necho hi", "print(1)")) == "print(1)"


def test_ipynb_nbformat3() -> None:
    nb = {
        "nbformat": 3,
        "worksheets": [
            {
                "cells": [
                    {"cell_type": "markdown", "source": ["text"]},
                    {"cell_type": "code", "input": ["%time\n", "a=1"]},
                ]
            }
        ],
    }
    assert notebook_to_script(json.dumps(nb)) == "a=1"


def test_ipynb_keeps_backslash_continuation() -> None:
    assert notebook_to_script(_nb("x = 10 \\\n% 3\n%time")) == "x = 10 \\\n% 3"


def test_ipynb_drops_magic_after_closed_bracket() -> None:
    assert notebook_to_script(_nb("x = (1,\n2)\n%time\ny = 1")) == "x = (1,\n2)\ny = 1"


def test_ipynb_large_cell_is_linear() -> None:
    lines = ["a=1", "%x"] * 30_000  # ~200 KB
    started = time.monotonic()
    script = notebook_to_script(_nb("\n".join(lines)))
    assert time.monotonic() - started < 1
    assert script == "\n".join(["a=1"] * (len(lines) // 2))
