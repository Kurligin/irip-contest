import io
import json
import tokenize
from pathlib import PurePath

_LANG_BY_SUFFIX = {
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".py": "python",
    ".ipynb": "python",
    ".c": "c",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
}


def decode_source(data: bytes) -> str:
    """Decode an uploaded file: UTF-16 with BOM, UTF-8 (with or without BOM),
    otherwise cp1251. NUL characters are dropped: Postgres text cannot hold them."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1251", errors="replace")
    return text.replace("\x00", "")


def _inside_statement(code: str) -> bool:
    """True if the code ends in the middle of a logical line (open bracket,
    backslash or an unterminated triple-quoted string)."""
    try:
        for _ in tokenize.generate_tokens(io.StringIO(code).readline):
            pass
    except tokenize.TokenError:
        return True
    except SyntaxError:  # e.g. bad dedent: not our business, the judge reports it
        return False
    return False


def _strip_magics(text: str) -> str:
    """Drop top-level %magic and !shell lines; indented ones become `pass`."""
    kept: list[str] = []
    for line in text.splitlines():
        body = line.lstrip()
        # tokenize only on candidate lines: they are rare, the check is quadratic
        if body.startswith(("%", "!")) and not _inside_statement("\n".join(kept)):
            if body != line:
                kept.append(line[: len(line) - len(body)] + "pass")
            continue
        kept.append(line)
    return "\n".join(kept)


def notebook_to_script(nb_text: str) -> str:
    """Join code cells of a Jupyter notebook (nbformat 3 or 4) without IPython
    magics: %%cell magic cells are dropped whole."""
    nb = json.loads(nb_text)
    if "worksheets" in nb:
        raw_cells = [c for ws in nb["worksheets"] for c in ws.get("cells", [])]
        key = "input"
    else:
        raw_cells, key = nb.get("cells", []), "source"
    cells = []
    for cell in raw_cells:
        if cell.get("cell_type") != "code":
            continue
        source = cell.get(key, "")
        text = "".join(source) if isinstance(source, list) else source
        if text.lstrip().startswith("%%"):
            continue
        script = _strip_magics(text)
        if script.strip():
            cells.append(script)
    return "\n\n".join(cells)


def lang_from_filename(name: str) -> str | None:
    return _LANG_BY_SUFFIX.get(PurePath(name).suffix.lower())
