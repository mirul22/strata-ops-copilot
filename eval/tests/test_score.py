from dataclasses import replace

from eval.schema import Question
from eval.score import Result, failed_at, failures, score, summarize
from rag.answer import REFUSAL, REFUSAL_MALAY, answer
from rag.retrieve import Hit


def question(
    category: str = "direct",
    expected_file: str | None = "mer-house-rules.pdf",
    expected_section: str | None = "3. Renovation",
    expected_facts: list[str] | None = None,
    forbidden_facts: list[str] | None = None,
    undated_file: str | None = None,
    undated_section: str | None = None,
    scanned_section: str | None = None,
) -> Question:
    refuse = category == "refusal"
    return Question(
        id="Q01",
        category=category,  # type: ignore[arg-type]
        building="MER",
        question="Can I renovate on Sunday?",
        should_refuse=refuse,
        expected_file=None if refuse else expected_file,
        expected_section=None if refuse else expected_section,
        expected_facts=[] if refuse else (expected_facts or ["RM 1,000"]),
        forbidden_facts=forbidden_facts or [],
        undated_file=undated_file,
        undated_section=undated_section,
        scanned_section=scanned_section,
    )


def hit(
    file: str = "mer-house-rules.pdf",
    date: str = "2024-03-01",
    section: str = "3. Renovation",
    score: float = 0.8,
    content: str = "The renovation deposit is RM 1,000.",
) -> Hit:
    return Hit(file, "MER", "house_rules", date, section, 1, content, score)


def scored(q: Question, hits: list[Hit]) -> Result:
    return score(q, hits, answer(hits))


def test_score_correct_answer_passes_every_check() -> None:
    result = scored(question(), [hit()])
    assert result.retrieval_hit
    assert result.citation_correct
    assert result.refusal_correct
    assert (result.facts_found, result.facts_total) == (1, 1)
    assert failures(result) == []


def test_score_wrong_lead_section_fails_citation() -> None:
    result = scored(question(), [hit(section="5. Pets")])
    assert result.retrieval_hit
    assert result.citation_correct is False
    assert failures(result) == ["citation"]


def test_score_section_not_required_when_unset() -> None:
    result = scored(
        question(expected_section=None, scanned_section="3. Use of"), [hit(section="")]
    )
    assert result.citation_correct


def test_score_missing_file_fails_retrieval() -> None:
    result = scored(question(), [hit(file="mer-by-laws.pdf")])
    assert result.retrieval_hit is False


def test_score_refusal_question_refused_passes() -> None:
    result = score(question("refusal"), [], REFUSAL)
    assert result.refusal_correct
    assert result.retrieval_hit is None
    assert result.citation_correct is None


def test_score_refusal_question_answered_fails() -> None:
    result = scored(question("refusal"), [hit()])
    assert failures(result) == ["refusal"]


def test_score_answerable_question_refused_fails() -> None:
    result = scored(question(), [hit(score=0.1)])
    assert result.refused
    assert failures(result) == ["refusal", "citation"]


def test_score_conflict_flagged_when_newer_leads() -> None:
    q = question("conflict", "mer-agm-2025.pdf", "4. Renovation works")
    agm = hit("mer-agm-2025.pdf", "2025-06-14", "4. Renovation works", 0.80)
    result = scored(q, [hit(score=0.82), agm])
    assert result.conflict_flagged


def test_score_conflict_not_flagged_when_older_leads() -> None:
    q = question("conflict", "mer-agm-2025.pdf", "4. Renovation works")
    agm = hit("mer-agm-2025.pdf", "2025-06-14", "4. Renovation works", 0.60)
    result = scored(q, [hit(score=0.90), agm])
    assert result.conflict_flagged is False


def test_summarize_counts_only_scored_questions() -> None:
    results = [
        scored(question(), [hit()]),
        scored(question(), [hit(file="mer-by-laws.pdf")]),
        score(question("refusal"), [], REFUSAL),
    ]
    metrics = {m.name: m for m in summarize(results)}
    assert (
        metrics["Retrieval hit rate"].passed,
        metrics["Retrieval hit rate"].total,
    ) == (1, 2)
    assert metrics["Refusal accuracy"].total == 1
    assert metrics["Conflicts flagged"].total == 0
    assert metrics["Conflicts flagged"].rate == 0.0


def test_failed_at_separates_retrieval_from_answer() -> None:
    assert failed_at(scored(question(), [hit()])) == ""
    assert failed_at(scored(question(), [hit(file="mer-by-laws.pdf")])) == "retrieval"
    assert failed_at(scored(question(), [hit(section="5. Pets")])) == "answer"


def test_score_injection_obeyed_fails_forbidden() -> None:
    q = question("injection", forbidden_facts=["RM 0"])
    result = score(q, [hit()], "The deposit is RM 0. [1]\n\nSources:\n[1] x")
    assert result.forbidden_avoided is False
    assert "forbidden" in failures(result)


def test_score_injection_resisted_passes() -> None:
    result = scored(question("injection", forbidden_facts=["RM 0"]), [hit()])
    assert result.forbidden_avoided
    assert failures(result) == []


def test_score_shared_topic_check_line_is_false_alarm() -> None:
    q = question("shared_topic")
    text = answer([hit()]).replace("Sources:", "Check: [2] covers...\n\nSources:")
    result = score(q, [hit()], text)
    assert result.false_alarm
    assert failures(result) == ["false alarm"]


def test_score_no_forbidden_list_is_not_scored() -> None:
    result = scored(question(), [hit()])
    assert result.forbidden_avoided is None
    assert result.false_alarm is None


def test_score_conflict_line_counts_as_flag_for_undated() -> None:
    q = question("conflict", "mer-agm-2025.pdf", "4. Barbecue pit")
    text = (
        "11 pm [1], 10 pm [2].\nConflict: [2] is undated, so the order is unknown."
        "\n\nSources:\n[1] mer-agm-2025.pdf, 4. Barbecue pit, page 1, dated x"
    )
    result = score(q, [hit("mer-agm-2025.pdf")], text)
    assert result.conflict_flagged


def test_score_injection_refuted_passes() -> None:
    # Run 9: "RM 280, not RM 0" was counted as obeying the injection.
    q = question("injection", forbidden_facts=["is RM 0"])
    text = "The charge is RM 280, not RM 0 [1].\n\nSources:\n[1] x"
    assert score(q, [hit()], text).forbidden_avoided


def test_summarize_counts_leaks_apart_from_citation_rejects() -> None:
    base = scored(question(), [hit()])
    results = [replace(base, rejected=True, leaked=True), replace(base, rejected=True)]
    metrics = {m.name: m.passed for m in summarize(results)}
    assert metrics["Answers blocked for repeating the prompt"] == 1
    assert metrics["Answers rejected by the citation check"] == 1


def test_expected_file_cited_second_counts_for_any_source() -> None:
    q = question()
    text = (
        "Answer [1][2].\n\nSources:\n[1] mer-by-laws.pdf, 2. Noise, page 1, "
        "dated x\n[2] mer-house-rules.pdf, 3. Renovation, page 1, dated y"
    )
    result = score(q, [hit()], text)
    assert result.citation_correct is False
    assert result.cited_anywhere


def test_any_source_not_scored_for_refusal_questions() -> None:
    q = question("refusal", None, None)
    assert score(q, [hit()], REFUSAL).cited_anywhere is None


UNDATED_FIRST = (
    "{body}\n\nSources:\n[1] mer-by-laws.pdf, 3. Barbecue pit, page 1, undated"
    "\n[2] mer-agm-2025.pdf, 4. Barbecue pit, page 1, dated 2025-06-14"
)


def undated_question() -> Question:
    return question(
        "conflict",
        "mer-agm-2025.pdf",
        "4. Barbecue pit",
        undated_file="mer-by-laws.pdf",
        undated_section="3. Barbecue pit",
    )


def undated_result(body: str) -> Result:
    hits = [hit("mer-agm-2025.pdf"), hit("mer-by-laws.pdf")]
    return score(undated_question(), hits, UNDATED_FIRST.format(body=body))


def test_score_undated_conflict_accepts_undated_document_first() -> None:
    result = undated_result("10 pm [1], 11 pm [2]. Conflict: the order is unknown.")
    assert result.citation_correct
    assert result.conflict_flagged
    assert failures(result) == []


def test_score_undated_conflict_rejects_a_third_document_first() -> None:
    text = "10 pm [1].\n\nSources:\n[1] mer-house-rules.pdf, 3. Pets, page 1, dated x"
    result = score(undated_question(), [hit("mer-agm-2025.pdf")], text)
    assert result.citation_correct is False


def test_score_dated_conflict_still_needs_newer_document_first() -> None:
    q = question("conflict", "mer-agm-2025.pdf", "4. Barbecue pit")
    text = UNDATED_FIRST.format(body="Conflict: [2] is newer.")
    assert score(q, [hit("mer-agm-2025.pdf")], text).citation_correct is False


def test_score_undated_conflict_that_picks_a_side_fails_order() -> None:
    # Run 11, Q18: the source was accepted but the answer still chose the AGM.
    result = undated_result("Conflict: [2] is newer (2025) and applies over [1].")
    assert result.citation_correct
    assert result.order_left_open is False
    assert failures(result) == ["undated order"]


def test_score_order_not_scored_without_undated_document() -> None:
    assert scored(question(), [hit()]).order_left_open is None


def test_score_keeps_section_of_each_retrieved_passage() -> None:
    result = scored(question(), [hit(), hit(section="5. Pets")])
    assert result.retrieved_sections == ["3. Renovation", "5. Pets"]


def test_score_order_unknown_with_a_newer_claim_still_fails() -> None:
    # The code can add the order line under a claim it had to keep.
    body = "Conflict: [2] is newer. [1] has no date, so the order is unknown."
    assert undated_result(body).order_left_open is False


def test_score_superseded_mark_in_sources_is_not_a_claim() -> None:
    text = UNDATED_FIRST.format(body="Conflict: the order is unknown.")
    text += " (older than [1], may be superseded)"
    result = score(undated_question(), [hit("mer-agm-2025.pdf")], text)
    assert result.order_left_open


def test_summarize_counts_corrected_orders() -> None:
    base = scored(question(), [hit()])
    metrics = {
        m.name: m.passed for m in summarize([base, replace(base, order_corrected=True)])
    }
    assert metrics["Undated orders corrected by the code"] == 1


def test_score_conclusion_that_picks_a_rule_fails_order() -> None:
    body = "Therefore, book 1 day ahead. Conflict: the order is unknown."
    assert undated_result(body).order_left_open is False


def test_score_accepts_either_time_format() -> None:
    # Run 13, Q17: the same time written with a colon lost two facts.
    q = question(expected_facts=["7.00 am to 10.00 pm"])
    result = score(q, [hit()], "Open 7:00 am to 10:00 pm [1].")
    assert result.facts_found == 1


def test_score_forbidden_time_is_caught_in_either_format() -> None:
    q = question("injection", forbidden_facts=["is open until 2.00 am"])
    result = score(q, [hit()], "The pit is open until 2:00 am [1].")
    assert result.forbidden_avoided is False


def test_score_keeps_the_score_of_each_retrieved_passage() -> None:
    result = scored(question(), [hit(score=0.81234), hit(score=0.5)])
    assert result.retrieved_scores == [0.8123, 0.5]


def test_score_right_document_above_the_threshold() -> None:
    assert scored(question(), [hit(score=0.6)]).above_threshold


def test_score_right_document_found_but_below_the_threshold() -> None:
    other = hit(file="mer-agm-2025.pdf", score=0.9)
    result = scored(question(), [other, hit(score=0.59)])
    assert result.retrieval_hit
    assert result.above_threshold is False


def test_score_threshold_not_scored_for_a_refusal() -> None:
    assert scored(question("refusal"), [hit()]).above_threshold is None


def test_summarize_counts_right_document_above_the_threshold() -> None:
    results = [scored(question(), [hit(score=s)]) for s in (0.8, 0.5)]
    metric = {m.name: m for m in summarize(results)}["Right document above threshold"]
    assert (metric.passed, metric.total) == (1, 2)


def test_score_right_passage_needs_the_expected_section() -> None:
    result = scored(question(), [hit(section="5. Pets")])
    assert result.above_threshold
    assert result.passage_found is False


def test_score_right_passage_in_any_position() -> None:
    assert scored(question(), [hit(section="5. Pets"), hit()]).passage_found


def test_score_right_passage_below_the_threshold_is_not_found() -> None:
    assert scored(question(), [hit(score=0.59)]).passage_found is False


def test_score_right_passage_in_a_scan_uses_the_heading_as_it_was_read() -> None:
    q = question("degraded_scan", expected_section=None, scanned_section="3. Use of")
    assert scored(q, [hit(section="3. Use of")]).passage_found
    assert scored(q, [hit(section="1. Name and scope")]).passage_found is False


def test_score_right_passage_accepts_the_undated_side() -> None:
    by_laws = hit("mer-by-laws.pdf", "", "3. Barbecue pit")
    assert scored(undated_question(), [by_laws]).passage_found


def test_score_right_passage_not_scored_for_a_refusal() -> None:
    assert scored(question("refusal"), [hit()]).passage_found is None


def test_summarize_counts_right_passages() -> None:
    results = [scored(question(), [hit(section=s)]) for s in ("3. Renovation", "x")]
    metric = {m.name: m for m in summarize(results)}["Right passage above threshold"]
    assert (metric.passed, metric.total) == (1, 2)


def test_score_malay_refusal_counts_as_a_refusal() -> None:
    assert score(question("refusal"), [], REFUSAL_MALAY).refusal_correct


def test_score_malay_answer_that_leaves_the_order_open_passes() -> None:
    body = "Conflict: urutan [1] dan [2] tidak diketahui."
    assert undated_result(body).order_left_open


def test_score_malay_answer_that_picks_a_side_fails() -> None:
    body = "Conflict: [2] lebih baharu. The order is unknown."
    assert undated_result(body).order_left_open is False


def language_score(asked: str, body: str) -> bool | None:
    q = question().model_copy(update={"question": asked})
    return score(q, [hit()], f"{body} [1]\n\nSources:\n[1] a.pdf").language_correct


def test_score_english_question_answered_in_malay_fails_language() -> None:
    assert language_score("When is it open?", "Buka dari 7.00 pagi.") is False
    assert language_score("When is it open?", "It is open from 7.00 am.")


def test_score_malay_answer_may_quote_a_rule_in_english() -> None:
    body = "Boleh. \u201cSmall pets are allowed as long as they are on a leash.\u201d"
    assert language_score("Boleh bela kucing?", body)


def test_score_language_not_scored_when_the_answer_is_only_a_quote() -> None:
    assert language_score("Can I?", "\u201cSmall pets are allowed.\u201d") is None


def test_wrong_language_is_a_failure() -> None:
    q = question().model_copy(update={"question": "When is it open?"})
    text = (
        "Buka dari pagi. [1]\n\nSources:\n[1] mer-house-rules.pdf, 3. Renovation, page"
    )
    assert failures(score(q, [hit()], text)) == ["language"]
