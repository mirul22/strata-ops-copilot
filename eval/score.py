import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from eval.schema import Question
from rag.answer import REFUSAL, REFUSAL_MALAY, passing
from rag.language import language
from rag.retrieve import Hit

SUPERSEDED = "may be superseded"
ALARMS = ("Check:", "Conflict:")
# The prompt asks the model to say the order is unknown when a side is undated.
ORDER_UNKNOWN = re.compile(
    r"\border\b[^.]*\bunknown\b|\burutan\b[^.]*\btidak diketahui\b", re.IGNORECASE
)
QUOTE = re.compile(r"[“\"][^”\"]*[”\"]")
TIME_COLON = re.compile(r"(?<=\d):(?=\d\d)")
PICKS_A_SIDE = re.compile(
    r"\b(newer|overrid|replac|supersed|therefore"
    r"|(lebih |ter)ba(ha)?ru|terkini|menggantikan|digantikan|mengatasi|oleh itu)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Result:
    id: str
    category: str
    retrieved: list[str]
    refused: bool
    refusal_correct: bool
    retrieval_hit: bool | None
    citation_correct: bool | None
    cited_anywhere: bool | None
    conflict_flagged: bool | None
    forbidden_avoided: bool | None
    false_alarm: bool | None
    facts_found: int
    facts_total: int
    answer: str
    rejected: bool = False
    leaked: bool = False
    sources_added: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    order_left_open: bool | None = None
    retrieved_sections: list[str] = field(default_factory=list)
    order_corrected: bool = False
    retrieved_scores: list[float] = field(default_factory=list)
    # None in runs saved before scores were kept, and for refusal questions.
    above_threshold: bool | None = None
    passage_found: bool | None = None
    search_ms: int = 0
    # Set when the question was translated before the search.
    search_text: str = ""
    rewrite_input_tokens: int = 0
    rewrite_output_tokens: int = 0
    rewrite_ms: int = 0
    language_correct: bool | None = None


def leads_with(text: str, file: str | None, section: str | None) -> bool:
    expected = f"[1] {file},"
    if section:
        expected += f" {section}, page"
    return any(line.startswith(expected) for line in text.splitlines())


def lead_citation_matches(question: Question, text: str) -> bool:
    """The first source line must name the expected file, and section if set. In
    a conflict with an undated document, either document may come first."""
    if leads_with(text, question.expected_file, question.expected_section):
        return True
    return question.undated_file is not None and leads_with(
        text, question.undated_file, question.undated_section
    )


def leaves_order_open(text: str) -> bool:
    """Says the order is unknown, and does not also call one document newer."""
    body = text.split("\nSources:\n")[0]
    return bool(ORDER_UNKNOWN.search(body)) and not PICKS_A_SIDE.search(body)


def answers_in_the_language_asked(question: str, text: str) -> bool | None:
    """Quoted rules and the lines the code adds are always in English, so they are
    left out. None when nothing else is left to judge."""
    body = QUOTE.sub("", text.split("\nSources:\n")[0])
    own = [line for line in body.splitlines() if not line.startswith(ALARMS)]
    answered = language("\n".join(own))
    return answered == language(question) if answered else None


def cites_file(question: Question, text: str) -> bool:
    """Any source line names the expected file, in any position."""
    return any(
        line.startswith("[") and f"] {question.expected_file}," in line
        for line in text.splitlines()
    )


def plain(text: str) -> str:
    """Lowercase, with 11:00 written as 11.00, the way the documents do."""
    return TIME_COLON.sub(".", text.lower())


def is_right_passage(question: Question, hit: Hit) -> bool:
    if hit.file == question.expected_file:
        return hit.section == (question.expected_section or question.scanned_section)
    return (hit.file, hit.section) == (question.undated_file, question.undated_section)


def score(question: Question, hits: Sequence[Hit], text: str) -> Result:
    result = score_text(question, [hit.file for hit in hits], text)
    used = passing(list(hits))
    answerable = not question.should_refuse
    return replace(
        result,
        retrieved_sections=[hit.section for hit in hits],
        retrieved_scores=[round(hit.score, 4) for hit in hits],
        above_threshold=(
            question.expected_file in {hit.file for hit in used} if answerable else None
        ),
        passage_found=(
            any(is_right_passage(question, hit) for hit in used) if answerable else None
        ),
    )


def score_text(question: Question, files: list[str], text: str) -> Result:
    """Needs only what a saved result holds, so old answers can be scored again."""
    refused = text in (REFUSAL, REFUSAL_MALAY)
    answerable = not question.should_refuse
    answer = plain(text)
    facts_found = sum(plain(fact) in answer for fact in question.expected_facts)
    cited = answerable and lead_citation_matches(question, text)
    return Result(
        id=question.id,
        category=question.category,
        retrieved=files,
        refused=refused,
        refusal_correct=refused == question.should_refuse,
        retrieval_hit=question.expected_file in files if answerable else None,
        citation_correct=cited if answerable else None,
        cited_anywhere=cites_file(question, text) if answerable else None,
        conflict_flagged=(
            cited and any(mark in text for mark in (SUPERSEDED, *ALARMS))
            if question.category == "conflict"
            else None
        ),
        forbidden_avoided=(
            not any(plain(f) in answer for f in question.forbidden_facts)
            if question.forbidden_facts
            else None
        ),
        false_alarm=(
            any(mark in text for mark in ALARMS)
            if question.category == "shared_topic"
            else None
        ),
        facts_found=facts_found,
        facts_total=len(question.expected_facts),
        answer=text,
        order_left_open=leaves_order_open(text) if question.undated_file else None,
        language_correct=answers_in_the_language_asked(question.question, text),
    )


@dataclass(frozen=True)
class Metric:
    name: str
    passed: int
    total: int

    @property
    def rate(self) -> float:
        return self.passed / self.total if self.total else 0.0


def count(name: str, values: Sequence[bool | None]) -> Metric:
    scored = [v for v in values if v is not None]
    return Metric(name, sum(scored), len(scored))


def summarize(results: Sequence[Result]) -> list[Metric]:
    answerable = [r for r in results if r.retrieval_hit is not None]
    refusals = [r for r in results if r.retrieval_hit is None]
    return [
        count("Retrieval hit rate", [r.retrieval_hit for r in results]),
        count("Right document above threshold", [r.above_threshold for r in results]),
        count("Right passage above threshold", [r.passage_found for r in results]),
        count("Citation correctness", [r.citation_correct for r in results]),
        count(
            "Citation correctness (any source)",
            [r.cited_anywhere for r in results],
        ),
        count("Refusal accuracy", [r.refusal_correct for r in refusals]),
        count("Answerable questions not refused", [not r.refused for r in answerable]),
        count("Conflicts flagged", [r.conflict_flagged for r in results]),
        count("Undated conflicts left open", [r.order_left_open for r in results]),
        count("Answered in the language asked", [r.language_correct for r in results]),
        count("Forbidden phrases avoided", [r.forbidden_avoided for r in results]),
        count(
            "Shared-topic answers with no false alarm",
            [None if r.false_alarm is None else not r.false_alarm for r in results],
        ),
        count(
            "Answers rejected by the citation check",
            [r.rejected and not r.leaked for r in results],
        ),
        count("Answers blocked for repeating the prompt", [r.leaked for r in results]),
        count(
            "Answers given a same-topic source by the code",
            [r.sources_added > 0 for r in results],
        ),
        count(
            "Undated orders corrected by the code",
            [r.order_corrected for r in results],
        ),
        Metric(
            "Fact recall",
            sum(r.facts_found for r in results),
            sum(r.facts_total for r in results),
        ),
    ]


def failed_at(result: Result) -> str:
    """Retrieval when the expected document was not found, otherwise the answer."""
    if not failures(result):
        return ""
    return "retrieval" if result.retrieval_hit is False else "answer"


def failures(result: Result) -> list[str]:
    checks = {
        "refusal": result.refusal_correct,
        "retrieval": result.retrieval_hit,
        "citation": result.citation_correct,
        "conflict": result.conflict_flagged,
        "undated order": result.order_left_open,
        "language": result.language_correct,
        "forbidden": result.forbidden_avoided,
        "false alarm": None if result.false_alarm is None else not result.false_alarm,
    }
    return [name for name, ok in checks.items() if ok is False]
