"""Splits a document into parents (what the model reads) and children (what is searched).

Every piece is a slice of one joined text, so its page numbers are exact.
"""

import bisect
import re
from dataclasses import dataclass, field

from legalmind.ingestion.extract import Page

PAGE_BREAK = "\n\n"
# "12.3 Payment", "ARTICLE IV", "Section 5", "SCHEDULE A", at the start of a line.
HEADING = re.compile(
    r"^(?=(?:(?:article|section|clause|schedule|annex|appendix|exhibit|chapter|part)\s+[\dA-Z]"
    r"|\d{1,2}(?:\.\d{1,2})?[.)]?\s+[A-Z]))",
    re.IGNORECASE | re.MULTILINE,
)
BREAKS = ("\n\n", "\n", ". ", "; ", " ")


@dataclass(frozen=True)
class Child:
    text: str
    page_start: int
    page_end: int


@dataclass(frozen=True)
class Parent:
    text: str
    page_start: int
    page_end: int
    children: list[Child] = field(default_factory=list)


def build_chunks(
    pages: list[Page], parent_size: int, child_size: int, child_overlap: int
) -> list[Parent]:
    text = PAGE_BREAK.join(page.text for page in pages)
    starts, position = [], 0
    for page in pages:
        starts.append(position)
        position += len(page.text) + len(PAGE_BREAK)

    def page_at(offset: int) -> int:
        return pages[bisect.bisect_right(starts, offset) - 1].number

    parents = []
    for start, end in _parent_spans(text, parent_size):
        children = [
            Child(text[a:b], page_at(a), page_at(b - 1))
            for a, b in split_span(text, start, end, child_size, child_overlap)
        ]
        parents.append(Parent(text[start:end], page_at(start), page_at(end - 1), children))
    return parents


def _parent_spans(text: str, size: int) -> list[tuple[int, int]]:
    """Cut at headings, then join short neighbours up to the size limit."""
    cuts = sorted({0, *(match.start() for match in HEADING.finditer(text)), len(text)})
    spans: list[tuple[int, int]] = []
    for start, end in zip(cuts, cuts[1:], strict=False):
        if spans and end - spans[-1][0] <= size:
            spans[-1] = (spans[-1][0], end)
        elif end - start <= size:
            spans.append((start, end))
        else:
            spans.extend(split_span(text, start, end, size, 0))
    return [span for span in (_strip(text, *span) for span in spans) if span[0] < span[1]]


def split_span(text: str, start: int, end: int, size: int, overlap: int) -> list[tuple[int, int]]:
    """Cut a span into pieces of at most `size`, at the most natural break available."""
    spans = []
    while end - start > size:
        cut = start + size
        for separator in BREAKS:
            # A break in the first half would waste space and could stop progress.
            found = text.rfind(separator, start + size // 2, start + size)
            if found != -1:
                cut = found + len(separator)
                break
        spans.append(_strip(text, start, cut))
        following = cut
        if overlap:
            space = text.find(" ", max(cut - overlap, start + 1), cut)
            following = space + 1 if space != -1 else cut
        start = following
    spans.append(_strip(text, start, end))
    return [span for span in spans if span[0] < span[1]]


def _strip(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end
