import json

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
    assert lang_from_filename("a.rs") == "rust"
    assert lang_from_filename("Main.java") == "java"
    assert lang_from_filename("a.txt") is None
    assert lang_from_filename("Makefile") is None
