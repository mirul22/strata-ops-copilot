import re
from dataclasses import dataclass

from rag.extract import DocMeta, Page

HEADING = re.compile(r"\d{1,2}\. [A-Z][^.]{0,60}")
# Word counts stand in for tokens (350 words is about 500 bge tokens), so
# chunking needs no model download.
MAX_WORDS = 350
OVERLAP_WORDS = 50

Word = tuple[str, int]


@dataclass(frozen=True)
class Chunk:
    meta: DocMeta
    index: int
    section: str
    page: int
    text: str


def split_windows[T](
    items: list[T], size: int = MAX_WORDS, overlap: int = OVERLAP_WORDS
) -> list[list[T]]:
    if len(items) <= size:
        return [items]
    windows = []
    for start in range(0, len(items), size - overlap):
        windows.append(items[start : start + size])
        if start + size >= len(items):
            break
    return windows


def split_sections(pages: list[Page]) -> list[tuple[str, list[Word]]]:
    """Split at numbered headings; a document with fewer than two is one section."""
    sections: list[tuple[str, list[Word]]] = [("", [])]
    for page in pages:
        for line in page.text.splitlines():
            if HEADING.fullmatch(line.strip()):
                sections.append((line.strip(), []))
            sections[-1][1].extend((word, page.number) for word in line.split())
    if len(sections) < 3:
        return [("", [word for _, words in sections for word in words])]
    return sections


def split_header(pages: list[Page]) -> tuple[str, list[Page]]:
    """Take the title and date lines off the first page."""
    if not pages:
        return "", pages
    lines = pages[0].text.splitlines()
    header_lines = lines[:2] if len(lines) > 1 and lines[1].startswith("Date:") else []
    rest = Page(pages[0].number, "\n".join(lines[len(header_lines) :]))
    return " ".join(header_lines), [rest, *pages[1:]]


def chunk_document(meta: DocMeta, pages: list[Page]) -> list[Chunk]:
    # A title-only chunk matched every question that named the building and
    # led most answers in the baseline eval. Each chunk carries the title
    # instead, so it keeps its building and document without a chunk of its own.
    header, pages = split_header(pages)
    chunks: list[Chunk] = []
    for section, words in split_sections(pages):
        for window in split_windows(words):
            if not window:
                continue
            text = " ".join([header, *(word for word, _ in window)]).strip()
            chunks.append(Chunk(meta, len(chunks), section, window[0][1], text))
    return chunks
