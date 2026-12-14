from collections.abc import Sequence
from dataclasses import dataclass

from eval.schema import Question
from rag.answer import REFUSAL
from rag.retrieve import Hit

SUPERSEDED = "may be superseded"
ALARMS = ("Check:", "Conflict:")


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


def lead_citation_matches(question: Question, text: str) -> bool:
    """The first source line must name the expected file, and section if set."""
    expected = f"[1] {question.expected_file},"
    if question.expected_section:
        expected += f" {question.expected_section}, page"
    return any(line.startswith(expected) for line in text.splitlines())


def cites_file(question: Question, text: str) -> bool:
    """Any source line names the expected file, in any position."""
    return any(
        line.startswith("[") and f"] {question.expected_file}," in line
        for line in text.splitlines()
    )


def score(question: Question, hits: Sequence[Hit], text: str) -> Result:
    refused = text == REFUSAL
    files = [hit.file for hit in hits]
    answerable = not question.should_refuse
    facts_found = sum(fact.lower() in text.lower() for fact in question.expected_facts)
    cited = answerable and lead_citation_matches(question, text)
    lowered = text.lower()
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
            not any(f.lower() in lowered for f in question.forbidden_facts)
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
        count("Citation correctness", [r.citation_correct for r in results]),
        count(
            "Citation correctness (any source)",
            [r.cited_anywhere for r in results],
        ),
        count("Refusal accuracy", [r.refusal_correct for r in refusals]),
        count("Answerable questions not refused", [not r.refused for r in answerable]),
        count("Conflicts flagged", [r.conflict_flagged for r in results]),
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
        "forbidden": result.forbidden_avoided,
        "false alarm": None if result.false_alarm is None else not result.false_alarm,
    }
    return [name for name, ok in checks.items() if ok is False]
