from pathlib import Path

import pytest

from data.generate.__main__ import main as generate
from rag.chunk import (
    MAX_WORDS,
    OVERLAP_WORDS,
    Chunk,
    chunk_document,
    split_sections,
    split_windows,
)
from rag.extract import DocMeta, Page, doc_meta, read_pages


@pytest.fixture(scope="module")
def docs_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    data_dir = tmp_path_factory.mktemp("rag") / "data"
    generate(data_dir)
    return data_dir / "docs"


def chunks_of(docs_dir: Path, name: str) -> list[Chunk]:
    path = docs_dir / name
    pages = read_pages(path)
    return chunk_document(doc_meta(path, pages), pages)


@pytest.mark.parametrize(
    ("name", "building", "doc_type", "date"),
    [
        ("mer-house-rules.pdf", "MER", "house_rules", "2024-03-01"),
        ("ser-by-laws.pdf", "SER", "by_laws", "2023-11-01"),
        ("cem-facility-rules.pdf", "CEM", "facility_rules", "2024-08-01"),
        ("mer-agm-2025.pdf", "MER", "agm_minutes", "2025-06-14"),
        ("cem-by-laws.pdf", "CEM", "by_laws", ""),
    ],
)
def test_doc_meta(
    docs_dir: Path, name: str, building: str, doc_type: str, date: str
) -> None:
    path = docs_dir / name
    meta = doc_meta(path, read_pages(path))
    assert (meta.file, meta.building, meta.doc_type, meta.date) == (
        name,
        building,
        doc_type,
        date,
    )


def test_unknown_file_name_raises(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="notes.pdf"):
        doc_meta(tmp_path / "notes.pdf", [Page(1, "text")])


def test_sections_follow_headings(docs_dir: Path) -> None:
    chunks = chunks_of(docs_dir, "mer-agm-2025.pdf")
    renovation = next(c for c in chunks if c.section == "4. Renovation works")
    assert "no renovation works are allowed on Sundays" in renovation.text
    assert all(c.page >= 1 for c in chunks)


def test_document_without_headings_uses_windows() -> None:
    words = " ".join(f"w{i}" for i in range(1000))
    sections = split_sections([Page(1, words)])
    assert [s for s, _ in sections] == [""]
    assert len(split_windows(sections[0][1])) > 1


def test_scanned_doc_chunks_stay_within_limit(docs_dir: Path) -> None:
    chunks = chunks_of(docs_dir, "ser-by-laws.pdf")
    assert chunks
    assert all(len(c.text.split()) <= MAX_WORDS for c in chunks)


def test_windows_overlap() -> None:
    words = [f"w{i}" for i in range(1000)]
    windows = split_windows(words)
    assert all(len(w) <= MAX_WORDS for w in windows)
    for current, following in zip(windows, windows[1:], strict=False):
        assert current[-OVERLAP_WORDS:] == following[:OVERLAP_WORDS]
    assert windows[-1][-1] == words[-1]


def test_no_title_only_chunks(docs_dir: Path) -> None:
    chunks = chunks_of(docs_dir, "mer-facility-rules.pdf")
    assert chunks[0].section == "1. Swimming pool"
    assert all(
        c.text.startswith("Residensi Meranti Facility Rules Date: 2024-03-01 ")
        for c in chunks
    )


def test_agm_preamble_kept_as_opening(docs_dir: Path) -> None:
    opening = chunks_of(docs_dir, "mer-agm-2025.pdf")[0]
    assert opening.section == ""
    assert "Minutes of the annual general meeting" in opening.text
    assert opening.text.count("Residensi Meranti AGM Minutes 2025") == 1


def test_document_without_date_line_has_no_header() -> None:
    meta = DocMeta("mer-by-laws.pdf", "MER", "by_laws", "")
    chunks = chunk_document(meta, [Page(1, "Some text\nmore text")])
    assert [c.text for c in chunks] == ["Some text more text"]


def test_no_text_lost(docs_dir: Path) -> None:
    for path in sorted(docs_dir.glob("*.pdf")):
        pages = read_pages(path)
        kept = {
            w
            for c in chunk_document(doc_meta(path, pages), pages)
            for w in c.text.split()
        }
        assert {w for p in pages for w in p.text.split()} <= kept


def test_rag_sources_never_use_answer_keys_or_seeds() -> None:
    for source in Path(__file__).parents[1].glob("*.py"):
        text = source.read_text(encoding="utf-8")
        assert "answer_key" not in text
        assert "seeds" not in text
