import asyncio
import io
import zipfile
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import materials
from app.config import get_settings
from app.materials import (
    CHUNK,
    ExtractError,
    build_tree,
    chunks,
    extract_text,
    read_moodle,
    select_fragments,
    stem,
    text_leaves,
    within_budget,
)
from app.models import Course, Material

MOODLE = "http://moodle.test"


def make_pdf(text: str) -> bytes:
    """A one-page PDF with an ASCII line of Helvetica text."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % i + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(
        b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
        % (len(objects) + 1, xref)
    )
    return out.getvalue()


def make_zip(files: dict[str, str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return out.getvalue()


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'


def make_docx(*paragraphs: str) -> bytes:
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    return make_zip(
        {"word/document.xml": f"<w:document {W}><w:body>{body}</w:body></w:document>"}
    )


def slide(text: str) -> str:
    return f"<p:sld {A} xmlns:p='p'><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:sld>"


# --- extraction -------------------------------------------------------------------


def test_pdf_text() -> None:
    text = extract_text("lec.PDF", make_pdf("Dijkstra with a heap"))
    assert "Dijkstra with a heap" in text


def test_docx_paragraphs() -> None:
    text = extract_text("lec.docx", make_docx("Алгоритм Дейкстры", "Куча пар"))
    assert text == "Алгоритм Дейкстры\nКуча пар"


def test_pptx_slides_in_number_order() -> None:
    data = make_zip(
        {
            "ppt/slides/slide10.xml": slide("десятый"),
            "ppt/slides/slide2.xml": slide("второй"),
            "ppt/slides/_rels/slide2.xml.rels": "<x/>",
        }
    )
    text = extract_text("talk.pptx", data)
    assert text.index("второй") < text.index("десятый")


def test_html_text_skips_scripts_and_keeps_structure() -> None:
    html = (
        "<script>alert(1)</script><style>p{}</style><h3>BFS</h3><p>Очередь &amp; "
        "массив</p><ul><li>n до 10<sup>5</sup></li></ul>"
    )
    text = extract_text("index.html", html.encode())
    assert "alert" not in text and "p{}" not in text
    assert "BFS\n\nОчередь & массив" in text
    assert "- n до 10^5" in text


def test_txt_in_cp1251() -> None:
    assert extract_text("notes.txt", "Граф".encode("cp1251")) == "Граф"


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("virus.exe", b"MZ"),
        ("empty.txt", b"   \n"),
        ("broken.docx", b"not a zip"),
        ("broken.pdf", b"%PDF-1.4 garbage"),
        (
            "late-bomb.docx",
            make_zip(
                {
                    "word/document.xml": "<!--" + "x" * 5000 + "-->"
                    '<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'
                }
            ),
        ),
        (
            "bomb.docx",
            make_zip(
                {"word/document.xml": '<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'}
            ),
        ),
    ],
)
def test_unreadable_files_raise_extract_error(name: str, data: bytes) -> None:
    with pytest.raises(ExtractError):
        extract_text(name, data)


def bytes_zip(files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return out.getvalue()


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le"])
def test_dtd_refused_in_utf16(encoding: str) -> None:
    # no "<!DOCTYPE" bytes in these: a byte check misses them, the parser does not
    part = '<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>'.encode(encoding)
    with pytest.raises(ExtractError, match="недопустимая разметка"):
        extract_text("bomb.docx", bytes_zip({"word/document.xml": part}))


def test_pptx_parts_unpacked_together_are_limited(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = make_zip({f"ppt/slides/slide{i}.xml": slide("x" * 100) for i in (1, 2)})
    assert extract_text("ok.pptx", data)
    one = zipfile.ZipFile(io.BytesIO(data)).getinfo("ppt/slides/slide1.xml")
    monkeypatch.setattr(materials, "MAX_UNZIPPED", one.file_size + 10)
    with pytest.raises(ExtractError, match="после распаковки"):
        extract_text("bomb.pptx", data)


def test_pptx_stops_reading_at_max_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(materials, "MAX_TEXT", 10)
    data = make_zip(
        {
            "ppt/slides/slide1.xml": slide("x" * 20),
            "ppt/slides/slide2.xml": "not xml",  # never parsed: the text is full
        }
    )
    assert extract_text("long.pptx", data).startswith("Слайд 1")


def test_budget_keeps_the_first_texts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(materials, "MAX_FILES", 2)
    monkeypatch.setattr(materials, "MAX_CHARS", 10)
    skipped: list[str] = []
    texts = [("a", "12345"), ("b", "1234567"), ("c", "123"), ("d", "1")]
    assert within_budget(texts, skipped) == [("a", "12345"), ("c", "123")]
    assert skipped == [f"b: {materials.OVER_BUDGET}", f"d: {materials.OVER_BUDGET}"]


# --- fragments --------------------------------------------------------------------


def test_chunks_cut_at_lines_and_keep_everything() -> None:
    text = "\n".join(f"строка номер {i} " + "x" * 80 for i in range(100))
    parts = chunks(text)
    assert all(len(p) <= CHUNK for p in parts)
    assert "".join(parts).replace("\n", "") == text.replace("\n", "")
    assert chunks("y" * 4000) == ["y" * 1500, "y" * 1500, "y" * 1000]


def test_stem_meets_word_forms() -> None:
    assert stem("графа") == stem("графы") == stem("графов") == "граф"
    assert stem("дейкстры") == stem("дейкстра")
    assert stem("вершина") == stem("вершины")


def test_fragments_prefer_the_hint_and_keep_material_order() -> None:
    bfs = "Обход в ширину: очередь вершин, массив расстояний. " * 30
    dijkstra = (
        "Алгоритм Дейкстры с кучей: релаксация рёбер, веса неотрицательные. " * 20
    )
    mst = "Остовное дерево: Крускал и система непересекающихся множеств. " * 30
    materials = [("bfs", bfs), ("dijkstra", dijkstra), ("mst", mst)]

    picked = select_fragments("реализовать Дейкстру с кучей", materials, limit=1500)

    assert [name for name, _ in picked] == ["dijkstra"]
    picked = select_fragments("дейкстра", materials, limit=4000)
    assert sum(len(t) for _, t in picked) <= 4000
    names = [name for name, _ in picked]
    assert "dijkstra" in names
    assert names == sorted(names, key=["bfs", "dijkstra", "mst"].index)


def test_fragments_without_a_match_come_from_the_start() -> None:
    picked = select_fragments("ничего общего", [("a", "первый"), ("b", "второй")])
    assert picked == [("a", "первый"), ("b", "второй")]


# --- the course tree --------------------------------------------------------------


def f(name: str, size: int = 100, path: str = "/", **kw: Any) -> dict[str, Any]:
    return {
        "type": "file",
        "filename": name,
        "filepath": path,
        "filesize": size,
        "fileurl": f"http://elsewhere/webservice/pluginfile.php/9/mod/content/0{path}{name}",
        "timemodified": 1000,
        **kw,
    }


SECTIONS: list[dict[str, Any]] = [
    {
        "id": 1,
        "name": "Материалы",
        "modules": [
            {
                "id": 10,
                "modname": "resource",
                "name": "Лекция 1",
                "contents": [f("l1.pdf")],
            },
            {
                "id": 11,
                "modname": "folder",
                "name": "Практики",
                "contents": [
                    f("p1.docx"),
                    f("photo.jpg"),
                    f("huge.pdf", size=30 * 2**20),
                ],
            },
            {"id": 12, "modname": "url", "name": "Сайт", "contents": []},
            {"id": 13, "modname": "label", "name": "Надпись"},
        ],
    },
    {
        "id": 2,
        "name": "Кратчайшие пути",
        "modules": [
            {
                "id": 20,
                "modname": "page",
                "name": "Конспект",
                "contents": [f("index.html"), f("pic.png")],
            },
            {
                "id": 21,
                "modname": "book",
                "name": "Учебник",
                "contents": [
                    {"type": "content", "filename": "structure", "content": "[]"},
                    f("index.html", path="/5/", content="Глава 1"),
                    f("index.html", path="/6/", content="Глава 2"),
                ],
            },
            {
                "id": 22,
                "modname": "lesson",
                "name": "Лекция-урок",
                "instance": 4,
                "contents": [],
            },
            {"id": 23, "modname": "quiz", "name": "Тест"},
            {"id": 24, "modname": "lti", "name": "Практика", "instance": 77},
        ],
    },
]


def by_id(nodes: list[Any]) -> dict[str, Any]:
    out = {}
    for n in nodes:
        out[n.id] = n
        out |= by_id(n.children)
    return out


def test_tree_from_course_contents() -> None:
    tree = build_tree(SECTIONS, "77")
    nodes = by_id(tree)

    assert [n.name for n in tree] == ["Материалы", "Кратчайшие пути"]
    assert "cm13" not in nodes  # labels are left out
    assert nodes["10:/l1.pdf"].has_text and nodes["10:/l1.pdf"].name == "Лекция 1"
    folder = nodes["cm11"]
    assert [(c.name, c.has_text) for c in folder.children] == [
        ("p1.docx", True),
        ("photo.jpg", False),
        ("huge.pdf", False),  # over 20 MB
    ]
    assert folder.children[0].path == "Материалы / Практики"
    assert not nodes["cm12"].has_text and not nodes["cm23"].has_text
    assert nodes["20:/index.html"].type == "page"
    assert [c.name for c in nodes["cm21"].children] == ["Глава 1", "Глава 2"]
    assert nodes["22"].has_text and nodes["22"].src == {"lesson": 4}
    # the section of the practice (LTI instance 77) is checked, the other is not
    assert nodes["s2"].checked and nodes["20:/index.html"].checked
    assert not nodes["cm23"].checked
    assert not nodes["s1"].checked


def test_text_leaves_expand_sections_and_folders() -> None:
    tree = build_tree(SECTIONS, "77")
    ids = {leaf.id for leaf in text_leaves(tree, {"cm11", "s2"})}
    assert ids == {
        "11:/p1.docx",
        "20:/index.html",
        "21:/5/index.html",
        "21:/6/index.html",
        "22",
    }


# --- reading with the cache -------------------------------------------------------


@pytest.fixture
def moodle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "moodle_url", MOODLE)
    monkeypatch.setattr(get_settings(), "moodle_ws_token", "tok")


def _course(session: Session) -> Course:
    course = Course(lti_context_id="3")
    session.add(course)
    session.commit()
    return course


@respx.mock
def test_read_moodle_downloads_once_per_timemodified(
    session: Session, moodle: None
) -> None:
    course = _course(session)
    # the host in fileurl is ignored: files come from MOODLE_URL
    route = respx.get(
        f"{MOODLE}/webservice/pluginfile.php/9/mod/content/0/p1.docx",
        params={"token": "tok"},
    ).mock(return_value=httpx.Response(200, content=make_docx("Текст практики")))
    leaves = text_leaves(build_tree(SECTIONS, "77"), {"cm11"})

    texts, skipped = asyncio.run(read_moodle(session, course, leaves))
    assert texts == [("p1.docx", "Текст практики")] and skipped == []
    asyncio.run(read_moodle(session, course, leaves))
    assert route.call_count == 1  # second time from the cache

    leaves[0].src["timemodified"] = 2000
    asyncio.run(read_moodle(session, course, leaves))
    assert route.call_count == 2
    rows = session.scalars(select(Material)).all()
    assert [(r.key, r.timemodified, r.path) for r in rows] == [
        ("11:/p1.docx", 2000, "Материалы / Практики")
    ]


@respx.mock
def test_read_moodle_names_what_failed(session: Session, moodle: None) -> None:
    course = _course(session)
    respx.get(url__regex=r".*/l1\.pdf").mock(return_value=httpx.Response(404))
    respx.post(f"{MOODLE}/webservice/rest/server.php").mock(
        return_value=httpx.Response(
            200,
            json={
                "pages": [
                    {"page": {"title": "Шаг 1", "contents": "<p>Релаксация ребра</p>"}},
                    {"page": {"title": "Шаг 2", "contents": "<p>Куча</p>"}},
                ]
            },
        )
    )
    leaves = text_leaves(build_tree(SECTIONS, "77"), {"10:/l1.pdf", "22"})

    texts, skipped = asyncio.run(read_moodle(session, course, leaves))

    assert texts == [("Лекция-урок", "Шаг 1\n\nРелаксация ребра\n\nШаг 2\n\nКуча")]
    assert skipped == ["Лекция 1: СДО не отдало файл"]


def test_download_without_token_is_a_moodle_error(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    course = _course(session)
    monkeypatch.setattr(get_settings(), "moodle_ws_token", "")
    leaves = text_leaves(build_tree(SECTIONS, "77"), {"10:/l1.pdf"})
    _, skipped = asyncio.run(read_moodle(session, course, leaves))
    assert skipped == ["Лекция 1: файл недоступен: нет адреса или токена СДО"]


@respx.mock
def test_moodle_down_while_reading_is_told_in_words(
    session: Session, moodle: None
) -> None:
    respx.get(url__regex=r".*/l1\.pdf").mock(side_effect=httpx.ReadTimeout("slow"))
    respx.post(f"{MOODLE}/webservice/rest/server.php").mock(
        side_effect=httpx.ConnectError("refused")
    )
    leaves = text_leaves(build_tree(SECTIONS, "77"), {"10:/l1.pdf", "22"})
    texts, skipped = asyncio.run(read_moodle(session, _course(session), leaves))
    assert texts == []
    assert sorted(skipped) == [
        "Лекция 1: СДО не отдало файл",
        "Лекция-урок: СДО не отдало страницы лекции",
    ]


def test_broken_file_is_told_in_words() -> None:
    with pytest.raises(ExtractError, match="^файл повреждён или не того формата$"):
        extract_text("a.docx", b"not a zip")
