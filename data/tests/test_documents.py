import random
from difflib import SequenceMatcher
from pathlib import Path

import pytest
from pypdf import PdfReader

from data.generate.__main__ import DOCS_SRC, DOCUMENTS_SEED
from data.generate.documents import (
    DISCLAIMER,
    DocKeyRow,
    degrade_text,
    generate_documents,
    load_document,
    plain_text,
)

SCANNED = "ser-by-laws"


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[DocKeyRow]]:
    out = tmp_path_factory.mktemp("docs")
    return out, generate_documents(DOCS_SRC, out, random.Random(DOCUMENTS_SEED))


def pdf_text(out: Path, slug: str) -> str:
    reader = PdfReader(out / f"{slug}.pdf")
    return " ".join(" ".join(page.extract_text().split()) for page in reader.pages)


def source_coverage(out: Path, slug: str) -> float:
    """Share of the source words found, in order, in the PDF text layer."""
    source = plain_text(load_document(DOCS_SRC / f"{slug}.md").body).split()
    found = pdf_text(out, slug).split()
    blocks = SequenceMatcher(None, source, found, autojunk=False).get_matching_blocks()
    return sum(block.size for block in blocks) / len(source)


def test_every_source_renders_a_pdf(built: tuple[Path, list[DocKeyRow]]) -> None:
    out, _ = built
    sources = {p.stem for p in DOCS_SRC.glob("*.md")}
    pdfs = {p.stem: p for p in out.glob("*.pdf")}
    assert len(sources) == 12
    assert set(pdfs) == sources
    assert all(p.read_bytes().startswith(b"%PDF") for p in pdfs.values())


def test_answer_key_lists_the_planted_documents(
    built: tuple[Path, list[DocKeyRow]],
) -> None:
    _, key = built
    assert {(k.issue_id, k.building, k.file, k.role) for k in key} == {
        ("SI-07", "MER", "mer-agm-2025.pdf", "current"),
        ("SI-07", "MER", "mer-house-rules.pdf", "outdated"),
        ("SI-08", "SER", "ser-by-laws.pdf", "scanned"),
        ("SI-09", "CEM", "cem-by-laws.pdf", "conflict"),
        ("SI-09", "CEM", "cem-agm-2025.pdf", "conflict"),
        ("CONTROL", "SER", "ser-agm-2025.pdf", "amends"),
        ("CONTROL", "SER", "ser-house-rules.pdf", "updated"),
    }


def test_si07_house_rules_keep_old_sunday_hours(
    built: tuple[Path, list[DocKeyRow]],
) -> None:
    out, _ = built
    assert "Sundays and public holidays: 10.00 am to 4.00 pm" in pdf_text(
        out, "mer-house-rules"
    )
    assert "no renovation works are allowed on Sundays and public holidays" in pdf_text(
        out, "mer-agm-2025"
    )


def test_si09_by_laws_and_agm_disagree_on_bbq_pit(
    built: tuple[Path, list[DocKeyRow]],
) -> None:
    out, _ = built
    by_laws = pdf_text(out, "cem-by-laws")
    agm = pdf_text(out, "cem-agm-2025")
    assert "closes at 10.00 pm" in by_laws
    assert "Date: not stated" in by_laws
    assert "open until 11.00 pm" in agm


def test_control_change_is_in_both_seroja_documents(
    built: tuple[Path, list[DocKeyRow]],
) -> None:
    out, _ = built
    sentence = "Visitor parking is limited to 2 consecutive nights."
    assert sentence in pdf_text(out, "ser-agm-2025")
    assert sentence in pdf_text(out, "ser-house-rules")


def test_si08_text_layer_is_degraded(built: tuple[Path, list[DocKeyRow]]) -> None:
    out, _ = built
    assert source_coverage(out, SCANNED) < 0.9
    for path in out.glob("*.pdf"):
        if path.stem != SCANNED:
            assert source_coverage(out, path.stem) > 0.9


def test_every_page_has_the_disclaimer(built: tuple[Path, list[DocKeyRow]]) -> None:
    out, _ = built
    for path in out.glob("*.pdf"):
        for page in PdfReader(path).pages:
            assert DISCLAIMER in " ".join(page.extract_text().split())


def test_degrade_text_changes_words_but_keeps_most() -> None:
    text = " ".join(["Residents leave Old Lobby clean."] * 60)
    degraded = degrade_text(text, random.Random(1))
    kept = set(text.split()) & set(degraded.split())
    assert degraded.split() != text.split()
    assert len(degraded.split()) < len(text.split())
    assert kept
    assert "\n" in degraded


def test_load_document_missing_building_raises(tmp_path: Path) -> None:
    path = tmp_path / "x.md"
    path.write_text("---\ntitle: X\ndoc_type: by_laws\n---\nBody\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing building"):
        load_document(path)
