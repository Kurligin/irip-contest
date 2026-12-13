"""Course materials as text: extraction from files, the course tree from Moodle,
the text cache and the choice of fragments for a task prompt.

Only text is kept, never the files. No embeddings: fragments are ranked by BM25
over crude stems, which is enough to find the lecture a teacher's hint is about.
"""

import asyncio
import io
import logging
import math
import re
import zipfile
from collections import Counter
from dataclasses import dataclass, field, replace
from html.parser import HTMLParser
from pathlib import PurePosixPath
from typing import Any
from xml.etree import ElementTree

import httpx
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.judging.source import decode_source
from app.models import Course, Material
from app.moodle_ws import MoodleError, call, download

log = logging.getLogger("app.materials")

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_TEXT = 300_000  # characters kept per material, about 150 pages
CHUNK = 1500
CONTEXT = 12_000  # characters of fragments in one prompt
TEXT_SUFFIXES = (".pdf", ".docx", ".pptx", ".txt", ".md", ".html", ".htm")
# modules whose text we read; the rest (url, quiz, forum, lti, ...) show greyed out
TEXT_MODULES = ("resource", "folder", "page", "book", "lesson")
# an XML part of a DOCX/PPTX bigger than this is a zip bomb, not a lecture,
# and so are all the parts of one file read together past MAX_UNZIPPED
MAX_XML_BYTES = 10 * 1024 * 1024
MAX_UNZIPPED = 30 * 1024 * 1024
# one generation reads at most this much, the rest is skipped with the reason
MAX_FILES = 50
MAX_CHARS = 3_000_000
OVER_BUDGET = (
    f"не прочитан: на одну генерацию не больше {MAX_FILES} файлов "
    f"и {MAX_CHARS // 10**6} млн символов"
)


class ExtractError(ValueError):
    """The file has no readable text."""


# --- extraction ---------------------------------------------------------------


def _limit(text: str) -> str:
    text = re.sub(r"[ \t]+", " ", text.replace("\x00", ""))
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()[:MAX_TEXT]


def _pdf(data: bytes) -> str:
    parts: list[str] = []
    size = 0
    for page in PdfReader(io.BytesIO(data)).pages:
        parts.append(page.extract_text() or "")
        size += len(parts[-1])
        if size > MAX_TEXT:
            break
    return "\n\n".join(parts)


class _NoDTD(ElementTree.TreeBuilder):
    """Office never writes a DTD; refused by the parser itself, so in UTF-16 too,
    where a byte search for "<!DOCTYPE" finds nothing."""

    def doctype(self, name: Any, pubid: Any, system: Any) -> None:
        raise ExtractError("в файле недопустимая разметка")


class _Parts:
    """XML parts of one DOCX/PPTX, their unpacked sizes counted together."""

    def __init__(self, zf: zipfile.ZipFile) -> None:
        self.zf, self.total = zf, 0

    def xml(self, name: str) -> ElementTree.Element:
        size = self.zf.getinfo(name).file_size  # zipfile never unpacks past it
        self.total += size
        if size > MAX_XML_BYTES or self.total > MAX_UNZIPPED:
            raise ExtractError("файл слишком большой после распаковки")
        parser = ElementTree.XMLParser(target=_NoDTD())
        parser.feed(self.zf.read(name))
        return parser.close()


def _paragraphs(root: ElementTree.Element, ns: str) -> list[str]:
    """Text of every <ns:p>: its <ns:t> runs joined, tabs and breaks kept."""
    out = []
    size = 0
    for p in root.iter(f"{{{ns}}}p"):
        if size > MAX_TEXT:
            break
        runs = []
        for el in p.iter():
            tag = el.tag.rsplit("}", 1)[-1]
            if tag == "t" and el.text:
                runs.append(el.text)
            elif tag == "tab":
                runs.append("\t")
            elif tag in ("br", "cr"):
                runs.append("\n")
        out.append("".join(runs))
        size += len(out[-1])
    return out


W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _docx(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return "\n".join(_paragraphs(_Parts(zf).xml("word/document.xml"), W))


def _pptx(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        slides = sorted(
            (n for n in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
            key=lambda n: int(re.sub(r"\D", "", n)),
        )
        parts, out, size = _Parts(zf), [], 0
        for i, n in enumerate(slides, 1):
            if size > MAX_TEXT:
                break
            out.append(f"Слайд {i}\n" + "\n".join(_paragraphs(parts.xml(n), A)))
            size += len(out[-1])
        return "\n\n".join(out)


class _HTMLText(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "pre"}
    SKIP = {"script", "style"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipping = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in self.SKIP:
            self.skipping += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("- ")
        elif tag == "sup":  # 10<sup>5</sup> is 10^5, not 105
            self.parts.append("^")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP:
            self.skipping = max(0, self.skipping - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skipping:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _HTMLText()
    parser.feed(html)
    parser.close()
    return _limit("".join(parser.parts))


def extract_text(filename: str, data: bytes) -> str:
    """Text of a PDF, DOCX, PPTX, HTML, TXT or MD file; ExtractError otherwise.

    CPU-bound (a long PDF takes seconds): call it in a thread."""
    suffix = PurePosixPath(filename.lower()).suffix
    try:
        if suffix == ".pdf":
            text = _pdf(data)
        elif suffix == ".docx":
            text = _docx(data)
        elif suffix == ".pptx":
            text = _pptx(data)
        elif suffix in (".html", ".htm"):
            text = html_to_text(decode_source(data))
        elif suffix in (".txt", ".md"):
            text = decode_source(data)
        else:
            raise ExtractError(
                "формат не поддерживается: нужен PDF, DOCX, PPTX, TXT или MD"
            )
    except ExtractError:
        raise
    except Exception as e:  # pypdf, zipfile and expat raise many kinds on a bad file
        log.warning("%s: %r", filename, e)
        raise ExtractError("файл повреждён или не того формата") from e
    text = _limit(text)
    if not text:
        raise ExtractError("в файле нет текста (скан без распознавания?)")
    return text


# --- fragments ------------------------------------------------------------------


def chunks(text: str, size: int = CHUNK) -> list[str]:
    """Pieces of about `size` characters, cut at paragraph or line ends."""
    out: list[str] = []
    current = ""
    for line in text.splitlines(keepends=True):
        while len(line) > size:  # a single huge line: cut it as is
            if current:
                out.append(current)
                current = ""
            out.append(line[:size])
            line = line[size:]
        if len(current) + len(line) > size and current:
            out.append(current)
            current = ""
        current += line
    if current.strip():
        out.append(current)
    return [c.strip() for c in out if c.strip()]


# shortcut: a crude Russian stemmer (an ending off, then 6 letters), no morphology;
# enough for lecture terms, swap for a real stemmer if ranking ever misses
_ENDING = re.compile(
    r"(ами|ями|ого|его|ому|ему|ыми|ими|ах|ях|ов|ев|ей|ой|ий|ый|ая|яя|ое|ее|ом|ем"
    r"|ам|ям|ую|юю|а|я|о|е|ы|и|у|ю|ь)$"
)


def stem(word: str) -> str:
    """«графа», «графы», «графов» → «граф»; «дейкстры», «дейкстра» → «дейкст»."""
    if len(word) > 4:
        cut = _ENDING.sub("", word)
        word = cut if len(cut) >= 3 else word
    return word[:6]


def stems(text: str) -> list[str]:
    return [stem(w) for w in re.findall(r"\w+", text.lower()) if len(w) > 1]


def bm25(
    query: list[str], docs: list[list[str]], k1: float = 1.5, b: float = 0.75
) -> list[float]:
    """BM25 score of every doc for the query terms."""
    if not docs:
        return []
    avg = sum(map(len, docs)) / len(docs) or 1.0
    df = Counter(t for d in docs for t in set(d))
    n = len(docs)
    scores = []
    for d in docs:
        tf = Counter(d)
        s = 0.0
        for t in set(query):
            if t not in tf:
                continue
            idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            s += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avg))
        scores.append(s)
    return scores


def select_fragments(
    query: str, materials: list[tuple[str, str]], limit: int = CONTEXT
) -> list[tuple[str, str]]:
    """(material name, fragment) pairs most relevant to the query, up to `limit`
    characters, in the order of the materials. Only matching pieces when any
    matches (fewer tokens to the model); without a match, from the start."""
    pieces = [(name, c) for name, text in materials for c in chunks(text)]
    scores = bm25(stems(query), [stems(c) for _, c in pieces])
    # best first; equal scores keep the material order
    order = sorted(range(len(pieces)), key=lambda i: -scores[i])
    if any(scores):
        order = [i for i in order if scores[i] > 0]
    chosen, total = [], 0
    for i in order:
        if total + len(pieces[i][1]) > limit:
            continue
        chosen.append(i)
        total += len(pieces[i][1])
    return [pieces[i] for i in sorted(chosen)]


def within_budget(
    texts: list[tuple[str, str]], skipped: list[str]
) -> list[tuple[str, str]]:
    """The first texts up to MAX_FILES and MAX_CHARS; the rest named in `skipped`."""
    kept, total = [], 0
    for name, text in texts:
        if len(kept) >= MAX_FILES or total + len(text) > MAX_CHARS:
            skipped.append(f"{name}: {OVER_BUDGET}")
            continue
        kept.append((name, text))
        total += len(text)
    return kept


# --- the course tree ------------------------------------------------------------


@dataclass
class Node:
    """A tree item for the teacher's window; `src` is what reading it needs."""

    id: str
    kind: str  # section | module | file
    type: str  # section, a Moodle module name, or the file suffix
    name: str
    path: str
    has_text: bool
    checked: bool = False
    children: list["Node"] = field(default_factory=list)
    src: dict[str, Any] = field(default_factory=dict, repr=False)


def _file_leaf(cmid: int, f: dict[str, Any], path: str, name: str = "") -> Node:
    filename = f.get("filename", "")
    readable = (
        filename.lower().endswith(TEXT_SUFFIXES)
        and int(f.get("filesize") or 0) <= MAX_FILE_BYTES
    )
    return Node(
        id=f"{cmid}:{f.get('filepath', '/')}{filename}",
        kind="file",
        type=PurePosixPath(filename.lower()).suffix.lstrip(".") or "file",
        name=name or filename,
        path=path,
        has_text=readable,
        src={
            "url": f.get("fileurl", ""),
            "filename": filename,
            "timemodified": int(f.get("timemodified") or 0),
        },
    )


def _module(m: dict[str, Any], path: str) -> Node:
    cmid, modname, name = int(m["id"]), m.get("modname", ""), m.get("name", "")
    files = [c for c in m.get("contents") or [] if c.get("type") == "file"]
    node = Node(f"cm{cmid}", "module", modname, name, path, False)
    inner = f"{path} / {name}"
    if modname == "resource" and files:  # the main file comes first
        return replace(_file_leaf(cmid, files[0], path, name), kind="module")
    if modname == "page":
        page = next((f for f in files if f.get("filename") == "index.html"), None)
        if page:
            leaf = _file_leaf(cmid, page, path, name)
            return replace(leaf, kind="module", type="page")
    if modname == "folder":
        node.children = [_file_leaf(cmid, f, inner) for f in files]
    if modname == "book":
        node.children = [
            _file_leaf(cmid, f, inner, f.get("content") or f.get("filename", ""))
            for f in files
            if f.get("filename") == "index.html"
        ]
    if modname == "lesson":
        node.id, node.has_text = str(cmid), True
        node.src = {"lesson": int(m.get("instance") or 0)}
    node.has_text = node.has_text or any(c.has_text for c in node.children)
    return node


def _check(node: Node) -> None:
    node.checked = node.has_text
    for c in node.children:
        _check(c)


def build_tree(sections: list[dict[str, Any]], resource_link_id: str) -> list[Node]:
    """Sections → modules → files from `core_course_get_contents`; the section
    holding the practice's LTI activity (resource link id = LTI instance id) is
    checked by default."""
    tree = []
    for s in sections:
        name = s.get("name") or "Общее"
        section = Node(f"s{s['id']}", "section", "section", name, "", False)
        section.children = [
            _module(m, name)
            for m in s.get("modules") or []
            if m.get("modname") != "label"  # labels are page decoration
        ]
        section.has_text = any(c.has_text for c in section.children)
        if any(
            m.get("modname") == "lti" and str(m.get("instance")) == resource_link_id
            for m in s.get("modules") or []
        ):
            _check(section)
        tree.append(section)
    return tree


def text_leaves(tree: list[Node], ids: set[str]) -> list[Node]:
    """Readable leaves under the given ids (a section or folder brings its files)."""
    out: list[Node] = []

    def walk(nodes: list[Node], picked: bool) -> None:
        for n in nodes:
            on = picked or n.id in ids
            if n.children:
                walk(n.children, on)
            elif on and n.has_text:
                out.append(n)

    walk(tree, False)
    return out


async def course_tree(client: httpx.AsyncClient, course: Course) -> list[dict]:
    return await call(
        client, "core_course_get_contents", courseid=course.lti_context_id
    )


# --- reading with the cache -------------------------------------------------------


async def _read_leaf(client: httpx.AsyncClient, leaf: Node) -> str:
    if "lesson" in leaf.src:
        try:
            pages = await call(
                client, "mod_lesson_get_pages", lessonid=leaf.src["lesson"]
            )
        except MoodleError as e:
            log.warning("lesson %s: %s", leaf.src["lesson"], e)
            raise MoodleError("СДО не отдало страницы лекции") from e
        html = "\n".join(
            f"<h3>{page.get('title', '')}</h3>{page.get('contents', '')}"
            for page in (p.get("page") or {} for p in pages.get("pages") or [])
        )
        text = await asyncio.to_thread(html_to_text, html)
        if not text:
            raise ExtractError("у лекции нет текста или нет прав на её страницы")
        return text
    data = await download(client, leaf.src["url"], MAX_FILE_BYTES)
    return await asyncio.to_thread(extract_text, leaf.src["filename"], data)


async def read_moodle(
    session: Session, course: Course, leaves: list[Node]
) -> tuple[list[tuple[str, str]], list[str]]:
    """(name, text) of each leaf, from the cache when timemodified is the same;
    the second list names what could not be read and why."""
    texts, skipped = [], []
    async with httpx.AsyncClient(timeout=60) as client:
        for leaf in leaves:
            stamp = int(leaf.src.get("timemodified") or 0)
            cached = session.scalars(
                select(Material).where(
                    Material.course_id == course.id,
                    Material.source == "moodle",
                    Material.key == leaf.id,
                )
            ).first()
            if cached and stamp and cached.timemodified == stamp:
                texts.append((leaf.name, cached.text))
                continue
            session.commit()  # no transaction open while Moodle answers
            try:
                text = await _read_leaf(client, leaf)
            except (ExtractError, MoodleError) as e:
                skipped.append(f"{leaf.name}: {e}")
                continue
            row = cached or Material(course_id=course.id, source="moodle", key=leaf.id)
            row.timemodified, row.name, row.path, row.text = (
                stamp,
                leaf.name,
                leaf.path,
                text,
            )
            session.add(row)
            try:
                session.commit()
            except IntegrityError:  # cached meanwhile by a run in another practice
                session.rollback()
            texts.append((leaf.name, text))
    return texts, skipped
