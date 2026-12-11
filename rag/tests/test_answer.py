from rag.answer import (
    NEAR_TIE,
    REFUSAL,
    THRESHOLD,
    answer,
    format_citation,
    order_by_recency,
)
from rag.retrieve import Hit


def hit(
    file: str = "mer-agm-2025.pdf",
    date: str = "2025-06-14",
    section: str = "4. Renovation works",
    score: float = 0.8,
    content: str = "No renovation on Sundays.",
) -> Hit:
    return Hit(file, "MER", "agm_minutes", date, section, 1, content, score)


def test_refuses_when_no_hit_passes_threshold() -> None:
    assert answer([hit(score=THRESHOLD - 0.01)]) == REFUSAL


def test_refuses_with_no_hits() -> None:
    assert answer([]) == REFUSAL


def test_citation_format() -> None:
    assert format_citation(1, hit()) == (
        "[1] mer-agm-2025.pdf, 4. Renovation works, page 1, dated 2025-06-14"
    )
    assert format_citation(2, hit(date="")).endswith("page 1, undated")
    assert format_citation(2, hit(date="2024-03-01"), newest_n=1).endswith(
        "dated 2024-03-01 (older than [1], may be superseded)"
    )


def test_newer_agm_preferred_over_older_rules() -> None:
    rules = hit("mer-house-rules.pdf", "2024-03-01", "3. Renovation", score=0.82)
    agm = hit(score=0.80)
    text = answer([rules, agm])
    assert text.startswith("No renovation on Sundays. [1]")
    assert "[1] mer-agm-2025.pdf" in text
    assert (
        "[2] mer-house-rules.pdf, 3. Renovation, page 1, dated 2024-03-01 (older"
        in text
    )


def test_much_better_older_hit_still_leads() -> None:
    rules = hit("mer-house-rules.pdf", "2024-03-01", score=0.90)
    agm = hit(score=0.90 - NEAR_TIE - 0.01)
    assert order_by_recency([agm, rules])[0] is rules


def test_undated_counts_as_oldest() -> None:
    undated = hit("cem-by-laws.pdf", "", score=0.81)
    dated = hit("cem-house-rules.pdf", "2024-08-01", score=0.80)
    assert order_by_recency([undated, dated])[0] is dated


def test_answer_lists_every_passing_hit_once() -> None:
    hits = [hit(section=f"{n}. Section", score=0.8) for n in range(1, 4)]
    hits.append(hit(section="9. Weak", score=0.2))
    text = answer(hits)
    assert text.count("mer-agm-2025.pdf") == 3
    assert "9. Weak" not in text
    assert text.endswith("Not legal advice.")
