import json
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
    """Decode an uploaded file: UTF-8 (with or without BOM), otherwise cp1251."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1251", errors="replace")


def notebook_to_script(nb_text: str) -> str:
    """Join code cells of a Jupyter notebook, dropping %magic and !shell lines."""
    cells = []
    for cell in json.loads(nb_text).get("cells", []):
        if cell.get("cell_type") != "code":
            continue
        source = cell.get("source", "")
        text = "".join(source) if isinstance(source, list) else source
        lines = [
            line
            for line in text.splitlines()
            if not line.lstrip().startswith(("%", "!"))
        ]
        if lines:
            cells.append("\n".join(lines))
    return "\n\n".join(cells)


def lang_from_filename(name: str) -> str | None:
    return _LANG_BY_SUFFIX.get(PurePath(name).suffix.lower())
