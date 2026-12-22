from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from ingest.models import TicketCategory
from rag.redact import redact

CREATE_TICKET = "create_ticket"
Priority = Literal["high", "medium", "low"]
Status = Literal["pending", "approved", "applied", "rejected"]
MAX_SUMMARY = 300


def clean(text: str) -> str:
    """One line with IC and phone numbers masked. Postgres cannot store some control
    characters, and joining the lines first finds a number split over two."""
    printable = "".join(c if c.isprintable() else " " for c in text)
    return redact(" ".join(printable.split()))


Redacted = Annotated[str, AfterValidator(clean)]


class TicketDecision(BaseModel):
    """The form the model fills in. It has no unit, resident or status, and a reply
    that adds one is not valid."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    decision: Literal["ticket", "no_ticket", "refuse"]
    category: TicketCategory | None
    priority: Priority | None
    summary: Redacted
    reason: Redacted

    @model_validator(mode="after")
    def ticket_is_complete(self) -> Self:
        if self.decision == "ticket":
            if self.category is None or self.priority is None:
                raise ValueError("a ticket needs a category and a priority")
            if not 0 < len(self.summary) <= MAX_SUMMARY:
                raise ValueError(f"a summary has 1 to {MAX_SUMMARY} characters")
        return self


class TicketPayload(BaseModel):
    """What the manager approves. Building, unit and resident come from the message
    record, never from the model."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    message_id: str
    building: str
    unit_id: str
    resident_id: str
    category: TicketCategory
    priority: Priority
    summary: Redacted = Field(min_length=1, max_length=MAX_SUMMARY)


class Action(BaseModel):
    action_id: str
    payload: TicketPayload
    status: Status
    decided_by: str | None
