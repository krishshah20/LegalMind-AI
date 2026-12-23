"""Turns an uploaded file into pages of text. The type is decided by content, not by name."""

import io
import logging
import re
import unicodedata
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from legalmind.config import Settings
from legalmind.errors import AppError, DocumentError

logger = logging.getLogger(__name__)

FileType = Literal["pdf", "docx", "image", "text"]
Ocr = Callable[[Image.Image], str]
Describe = Callable[[Image.Image], str]

MAX_UNPACKED_BYTES = 200 * 1024 * 1024
MAX_IMAGE_PIXELS = 50_000_000
OCR_DPI = 200


@dataclass(frozen=True)
class Page:
    number: int  # starts at 1
    text: str
    ocr: bool = False


@dataclass(frozen=True)
class Extracted:
    file_type: FileType
    pages: list[Page]
    warnings: list[str]


def detect_type(content: bytes) -> FileType:
    if not content.strip():
        raise DocumentError("This file is empty.")
    if b"%PDF-" in content[:1024]:
        return "pdf"
    if content.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if "word/document.xml" in archive.namelist():
                    return "docx"
        except zipfile.BadZipFile:
            pass
        raise DocumentError("This file type is not supported. Use PDF, DOCX, TXT or an image.")
    try:
        with Image.open(io.BytesIO(content), formats=["PNG", "JPEG", "TIFF", "WEBP", "BMP"]):
            return "image"
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        pass
    if _decode(content) is not None:
        return "text"
    raise DocumentError("This file type is not supported. Use PDF, DOCX, TXT or an image.")


def extract(
    content: bytes, settings: Settings, ocr: Ocr, describe: Describe | None = None
) -> Extracted:
    file_type = detect_type(content)
    readers: dict[FileType, Callable[[], tuple[list[Page], list[str]]]] = {
        "pdf": lambda: _read_pdf(content, settings, ocr),
        "docx": lambda: ([Page(1, _read_docx(content))], []),
        "image": lambda: _read_image(content, settings, ocr, describe),
        "text": lambda: ([Page(1, _decode(content) or "")], []),
    }
    raw, warnings = readers[file_type]()
    pages = [Page(page.number, normalise(page.text), page.ocr) for page in raw]
    if not any(page.text for page in pages):
        raise DocumentError("No readable text was found in this file.")
    return Extracted(file_type, pages, warnings)


def normalise(text: str) -> str:
    """Repair common extraction damage without changing the wording."""
    text = unicodedata.normalize("NFKC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c)[0] != "C")
    text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)  # words split across lines
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _decode(content: bytes) -> str | None:
    if content.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return content.decode("utf-16")
        except UnicodeDecodeError:
            return None
    if b"\x00" in content:
        return None
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", errors="replace")
        control = sum(ord(c) < 32 and c not in "\n\r\t\f" for c in text)
        return text if control + text.count("\ufffd") < len(text) * 0.01 else None


def _read_image(
    content: bytes, settings: Settings, ocr: Ocr, describe: Describe | None
) -> tuple[list[Page], list[str]]:
    image = _open_image(content)
    text, warnings = ocr(image), []
    if describe and len(text.strip()) <= settings.vision_max_text:
        try:
            description = describe(image).strip()
        except AppError as error:
            warnings.append(f"The photo could not be described: {error}")
        else:
            if description:
                note = "Description of the photo, written by an AI model and possibly wrong:"
                text = f"{text.strip()}\n\n{note}\n{description}".strip()
    return [Page(1, text, ocr=True)], warnings


def _open_image(content: bytes) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(content))
        if image.width * image.height > MAX_IMAGE_PIXELS:
            raise DocumentError("This image is too large. Use one below 50 megapixels.")
        # Phone photos store their rotation as metadata.
        return ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, Image.DecompressionBombError) as error:
        raise DocumentError("This image is damaged and cannot be read.") from error


def _read_docx(content: bytes) -> str:
    # Imported here because it is only needed for this format.
    import docx
    from docx.table import Table

    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED_BYTES:
                raise DocumentError("This DOCX file is too large when unpacked.")
        document = docx.Document(io.BytesIO(content))
        parts = []
        for block in document.iter_inner_content():
            if isinstance(block, Table):
                rows = [" | ".join(cell.text.strip() for cell in row.cells) for row in block.rows]
                parts.append("\n".join(rows))
            else:
                parts.append(block.text)
        return "\n\n".join(part for part in parts if part.strip())
    except DocumentError:
        raise
    except Exception as error:  # python-docx raises many types for damaged files
        raise DocumentError("This DOCX file is damaged and cannot be read.") from error


def _read_pdf(content: bytes, settings: Settings, ocr: Ocr) -> tuple[list[Page], list[str]]:
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted and not reader.decrypt(""):
            raise DocumentError("This PDF is password protected. Remove the password first.")
        count = len(reader.pages)
        if count > settings.max_pages:
            raise DocumentError(f"This PDF has {count} pages. The limit is {settings.max_pages}.")
        texts = [page.extract_text() or "" for page in reader.pages]
    except DocumentError:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        raise DocumentError("This PDF is damaged and cannot be read.") from error

    # Decided per page, so a contract with scanned signature pages works.
    scanned = [i for i, text in enumerate(texts) if len(text.strip()) < settings.ocr_min_characters]
    warnings = []
    if len(scanned) > settings.max_ocr_pages:
        warnings.append(
            f"Only the first {settings.max_ocr_pages} of {len(scanned)} scanned pages were read."
        )
        scanned = scanned[: settings.max_ocr_pages]
    recognised: dict[int, str] = {}
    if scanned:
        try:
            recognised = _ocr_pages(content, scanned, ocr)
        except DocumentError as error:
            if len(scanned) == count:
                raise
            warnings.append(f"{len(scanned)} scanned pages were skipped: {error}")
    pages = [
        Page(i + 1, recognised.get(i) or text, ocr=bool(recognised.get(i)))
        for i, text in enumerate(texts)
    ]
    return pages, warnings


def _ocr_pages(content: bytes, indexes: list[int], ocr: Ocr) -> dict[int, str]:
    import pypdfium2 as pdfium

    try:
        document: Any = pdfium.PdfDocument(content)
    except pdfium.PdfiumError as error:
        raise DocumentError("This PDF is damaged and cannot be read.") from error
    try:
        result = {}
        for index in indexes:
            page = document[index]
            width, height = page.get_size()
            # Very large pages are rendered at a lower resolution to protect memory.
            scale = min(OCR_DPI / 72, (MAX_IMAGE_PIXELS / 4 / (width * height)) ** 0.5)
            result[index] = ocr(page.render(scale=scale).to_pil().convert("RGB"))
        return result
    finally:
        document.close()
