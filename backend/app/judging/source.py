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


def _strip_magics(text: str) -> str:
    """Drop top-level %magic and !shell lines; indented ones become `pass`.

    One tokenizer pass: it reads lines lazily, so when it asks for the next line
    the tokens seen so far tell whether a statement is still open (bracket,
    backslash or a triple-quoted string): then the line is code and stays.
    """
    pending = iter(text.splitlines())
    kept: list[str] = []
    depth = 0
    boundary = True

    def readline() -> str:
        for line in pending:
            body = line.lstrip()
            if body.startswith(("%", "!")) and boundary:
                if body == line:
                    continue
                line = line[: len(line) - len(body)] + "pass"
            kept.append(line)
            return line + "\n"
        return ""

    try:
        for tok in tokenize.generate_tokens(readline):
            if tok.type == tokenize.OP and tok.string in ("(", "[", "{"):
                depth += 1
            elif tok.type == tokenize.OP and tok.string in (")", "]", "}"):
                depth = max(depth - 1, 0)
            boundary = tok.type == tokenize.NEWLINE or (
                tok.type == tokenize.NL and depth == 0
            )
    except (tokenize.TokenError, SyntaxError):
        # e.g. a bad dedent: not our business, the judge reports it
        boundary = True
        for _ in iter(readline, ""):
            pass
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
