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


def chunk_document(meta: DocMeta, pages: list[Page]) -> list[Chunk]:
    chunks: list[Chunk] = []
    for section, words in split_sections(pages):
        for window in split_windows(words):
            if not window:
                continue
            text = " ".join(word for word, _ in window)
            chunks.append(Chunk(meta, len(chunks), section, window[0][1], text))
    return chunks
