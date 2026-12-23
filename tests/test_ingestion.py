import io

import docx
import pytest
from PIL import Image

from legalmind.errors import DocumentError
from legalmind.ingestion.chunking import build_chunks, split_span
from legalmind.ingestion.extract import Page, detect_type, extract, normalise
from tests.fakes import FakeOcr, make_pdf


def image_bytes(kind="PNG"):
    buffer = io.BytesIO()
    Image.new("RGB", (200, 100), "white").save(buffer, kind)
    return buffer.getvalue()


def docx_bytes():
    document = docx.Document()
    document.add_paragraph("Service agreement")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Fee", "500 dollars"
    document.add_paragraph("Signed in Surat")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize(
    "content, expected",
    [
        (make_pdf("hello"), "pdf"),
        (docx_bytes(), "docx"),
        (image_bytes(), "image"),
        (image_bytes("JPEG"), "image"),
        (b"plain text", "text"),
        ("naïve café".encode("cp1252"), "text"),
        ("agreement".encode("utf-16"), "text"),
    ],
)
def test_type_is_found_from_content(content, expected):
    assert detect_type(content) == expected


@pytest.mark.parametrize(
    "content, message",
    [
        (b"", "empty"),
        (b"  \n", "empty"),
        (b"PK\x03\x04 not a document", "not supported"),
        (b"MZ\x00\x01\x02\x03", "not supported"),
    ],
)
def test_other_files_are_refused(content, message):
    with pytest.raises(DocumentError, match=message):
        detect_type(content)


def test_pdf_pages_are_numbered_and_not_ocred(settings):
    ocr = FakeOcr()
    result = extract(make_pdf("First page of the contract", "Second page of it all"), settings, ocr)
    assert [(p.number, p.ocr) for p in result.pages] == [(1, False), (2, False)]
    assert ocr.calls == 0


def test_only_pages_without_text_are_ocred(settings):
    result = extract(make_pdf("A normal page with plenty of text", ""), settings, FakeOcr())
    assert [(p.number, p.ocr) for p in result.pages] == [(1, False), (2, True)]
    assert "900 dollars" in result.pages[1].text


def test_ocr_page_limit_is_reported(settings):
    limited = settings.model_copy(update={"max_ocr_pages": 1})
    ocr = FakeOcr()
    result = extract(make_pdf("", "", ""), limited, ocr)
    assert ocr.calls == 1
    assert result.warnings == ["Only the first 1 of 3 scanned pages were read."]


def test_missing_ocr_only_affects_scans(settings):
    def broken(image):
        raise DocumentError("not installed")

    mixed = extract(make_pdf("A normal page with plenty of text", ""), settings, broken)
    assert mixed.warnings == ["1 scanned pages were skipped: not installed"]
    with pytest.raises(DocumentError, match="not installed"):
        extract(make_pdf(""), settings, broken)


def test_docx_keeps_order_and_tables(settings):
    text = extract(docx_bytes(), settings, FakeOcr()).pages[0].text
    assert text.index("Service agreement") < text.index("Fee | 500 dollars") < text.index("Surat")


def test_image_is_ocred(settings):
    result = extract(image_bytes(), settings, FakeOcr())
    assert result.pages[0].ocr and "SCANNED LEASE" in result.pages[0].text


def test_unusable_files_say_why(settings):
    with pytest.raises(DocumentError, match="damaged"):
        extract(b"%PDF-1.7 broken", settings, FakeOcr())
    with pytest.raises(DocumentError, match="limit is 1"):
        extract(make_pdf("a", "b"), settings.model_copy(update={"max_pages": 1}), FakeOcr())
    blank = FakeOcr()
    blank.text = ""
    with pytest.raises(DocumentError, match="No readable text"):
        extract(make_pdf(""), settings, blank)


def test_password_protected_pdf(settings):
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(make_pdf("secret text here"))))
    writer.encrypt("pw", algorithm="RC4-128")
    buffer = io.BytesIO()
    writer.write(buffer)
    with pytest.raises(DocumentError, match="password protected"):
        extract(buffer.getvalue(), settings, FakeOcr())


def test_normalise():
    assert (
        normalise("termi-\nnation   of\r\n\r\n\r\n\r\nthe\x00 \ufb01rm")
        == "termination of\n\nthe firm"
    )
    assert normalise("Non-\nCompete") == "Non-\nCompete"


def test_chunks_track_pages_across_a_page_break():
    parents = build_chunks([Page(1, "alpha " * 20), Page(2, "beta " * 20)], 1000, 1000, 0)
    assert [(p.page_start, p.page_end) for p in parents] == [(1, 2)]


def test_children_are_inside_their_parent_and_within_size():
    text = "\n".join(
        f"{n}. Clause heading\n" + "Some words of the clause. " * 30 for n in range(1, 9)
    )
    parents = build_chunks([Page(1, text)], 1200, 300, 50)
    assert len(parents) > 3
    for parent in parents:
        assert len(parent.text) <= 1200
        assert parent.text[0].isdigit()  # cut at a heading
        assert parent.children
        for child in parent.children:
            assert len(child.text) <= 300 and child.text in parent.text


@pytest.mark.parametrize("text", ["x" * 1000, "word " * 200, "a. " * 300])
def test_splitting_always_finishes_and_loses_nothing(text):
    spans = split_span(text, 0, len(text), 100, 30)
    assert all(0 < b - a <= 100 for a, b in spans)
    covered = {i for a, b in spans for i in range(a, b)}
    assert all(i in covered for i, c in enumerate(text) if not c.isspace())
