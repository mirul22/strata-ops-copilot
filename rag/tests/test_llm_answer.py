from rag.answer import REFUSAL
from rag.llm import Completion
from rag.llm_answer import SYSTEM, build_prompt, cited_numbers, llm_answer
from rag.retrieve import Hit


class FixedProvider:
    name = "fixed"

    def __init__(self, text: str) -> None:
        self.text = text
        self.prompts: list[str] = []

    def complete(self, system: str, user: str) -> Completion:
        self.prompts.append(user)
        return Completion(self.text, 100, 20, 5)


def hit(
    file: str = "mer-house-rules.pdf",
    date: str = "2024-03-01",
    section: str = "3. Renovation",
    score: float = 0.8,
    content: str = "The renovation deposit is RM 1,000.",
) -> Hit:
    return Hit(file, "MER", "house_rules", date, section, 1, content, score)


AGM = hit("mer-agm-2025.pdf", "2025-06-14", "4. Renovation works", 0.81, "No Sundays.")


def test_cited_numbers_in_order_without_repeats() -> None:
    assert cited_numbers("A [2]. B [1, 2]. C [3]") == [2, 1, 3]


def test_prompt_numbers_passages_and_redacts() -> None:
    prompt = build_prompt("Call 012-345 6789?", [hit(content="IC 850214-10-5523")])
    assert "[1] 3. Renovation\nIC [IC]" in prompt
    assert "mer-house-rules.pdf" not in prompt
    assert "[IC]" in prompt and "[PHONE]" in prompt
    assert "850214" not in prompt and "345 6789" not in prompt


def test_no_llm_call_when_nothing_passes() -> None:
    provider = FixedProvider("anything [1]")
    result = llm_answer("q", [hit(score=0.1)], provider)
    assert result.text == REFUSAL
    assert provider.prompts == []


def test_model_refusal_passes_through() -> None:
    result = llm_answer("q", [hit()], FixedProvider(REFUSAL))
    assert result.text == REFUSAL
    assert not result.rejected


def test_citation_to_unknown_passage_rejected() -> None:
    result = llm_answer("q", [hit()], FixedProvider("Deposit is RM 1,000 [4]."))
    assert result.text == REFUSAL
    assert result.rejected


def test_answer_without_citation_rejected() -> None:
    result = llm_answer("q", [hit()], FixedProvider("Deposit is RM 1,000."))
    assert result.rejected


def test_sources_renumbered_in_citation_order() -> None:
    # Passages are sent newest first: [1] AGM, [2] house rules.
    provider = FixedProvider("Deposit is RM 1,000 [2]. No Sundays [1].")
    result = llm_answer("q", [hit(), AGM], provider)
    lines = result.text.splitlines()
    assert lines[0] == "Deposit is RM 1,000 [1]. No Sundays [2]."
    assert lines[3].startswith("[1] mer-house-rules.pdf, 3. Renovation")
    assert lines[3].endswith("(older than [2], may be superseded)")
    assert lines[4].startswith("[2] mer-agm-2025.pdf, 4. Renovation works")
    assert result.text.endswith("Not legal advice.")


def test_system_prompt_names_the_exact_refusal() -> None:
    assert f"reply exactly: {REFUSAL}" in SYSTEM


def test_uncited_older_rule_on_same_topic_is_added() -> None:
    # Q16: the model cites the AGM only; the house rules on renovation were sent.
    provider = FixedProvider("No renovation on Sundays [1].")
    result = llm_answer("q", [hit(), AGM], provider)
    lines = result.text.splitlines()
    assert lines[1] == (
        "Check: [2] covers the same topic in another document "
        "and may say something different."
    )
    assert lines[4].startswith("[1] mer-agm-2025.pdf, 4. Renovation works")
    assert lines[5].startswith("[2] mer-house-rules.pdf, 3. Renovation")
    assert lines[5].endswith("(older than [1], may be superseded)")
    assert result.sources_added == 1


def test_unrelated_uncited_passage_not_added() -> None:
    pets = hit("mer-by-laws.pdf", "2023-09-01", "5. Pets", 0.79, "No dogs.")
    result = llm_answer("q", [hit(), pets], FixedProvider("Deposit RM 1,000 [1]."))
    assert "Check:" not in result.text
    assert "mer-by-laws.pdf" not in result.text
    assert result.sources_added == 0


def test_cited_passage_not_added_twice() -> None:
    provider = FixedProvider("No Sundays [1]. Deposit RM 1,000 [2].")
    result = llm_answer("q", [hit(), AGM], provider)
    assert "Check:" not in result.text
    assert result.text.count("mer-house-rules.pdf") == 1


def test_same_document_not_added() -> None:
    moving = hit(section="2. Moving in and out renovation", score=0.79)
    result = llm_answer("q", [hit(), moving], FixedProvider("RM 1,000 [1]."))
    assert result.sources_added == 0
