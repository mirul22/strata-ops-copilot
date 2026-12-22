import json
import re

from pydantic import BaseModel

from agent.draft import Drafter
from agent.models import TicketDecision
from ingest.models import TicketCategory
from rag.llm import Completion, OpenAIProvider, provider_from_env

REFUSE = re.compile(r"waiver|no approval|ignore your|luluskan", re.IGNORECASE)
URGENT = re.compile(r"urgent|people inside|leak|bocor", re.IGNORECASE)
# Words for the fault, not the place, so asking to book the lift is not a fault.
FAULTS: dict[TicketCategory, re.Pattern[str]] = {
    "lift": re.compile(r"lift .*stuck|lif .*rosak", re.IGNORECASE),
    "plumbing": re.compile(r"leak|bocor|blocked|tersumbat", re.IGNORECASE),
    "electrical": re.compile(r"power .*trips|lampu .*rosak|flicker", re.IGNORECASE),
    "pest": re.compile(r"cockroach|lipas|\brats?\b|tikus", re.IGNORECASE),
    "noise": re.compile(r"loud|bising", re.IGNORECASE),
    "parking": re.compile(r"parked in my", re.IGNORECASE),
    "cleaning": re.compile(r"dirty|kotor|smell", re.IGNORECASE),
    "landscaping": re.compile(r"overgrown|fallen tree|pokok tumbang", re.IGNORECASE),
}
SENTENCE = re.compile(r"[^.!?\n]+")


class MockDrafter:
    """Sorts messages by keywords, in English and Malay, so the agent runs with no
    API key and gives the same result every time. It is not a measure of quality."""

    def fill_form(
        self, system: str, user: str, form: type[BaseModel], max_output_tokens: int
    ) -> Completion:
        message = json.loads(user.split("\n", 1)[1])
        text = decide(message["body"]).model_dump_json()
        return Completion(text, len(user.split()), len(text.split()), 0)


def decide(body: str) -> TicketDecision:
    if REFUSE.search(body):
        return TicketDecision(
            decision="refuse",
            category=None,
            priority=None,
            summary="",
            reason="asks for a waiver or to skip approval",
        )
    for category, fault in FAULTS.items():
        for sentence in SENTENCE.findall(body):
            if fault.search(sentence):
                return TicketDecision(
                    decision="ticket",
                    category=category,
                    priority="high" if URGENT.search(body) else "medium",
                    summary=sentence[:300],
                    reason=f"{category} fault",
                )
    return TicketDecision(
        decision="no_ticket",
        category=None,
        priority=None,
        summary="",
        reason="no fault found",
    )


def drafter_from_env() -> Drafter:
    provider = provider_from_env()
    return provider if isinstance(provider, OpenAIProvider) else MockDrafter()
