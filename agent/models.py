from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, model_validator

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


def fits(text: str) -> str:
    if not 0 < len(text) <= MAX_SUMMARY:
        raise ValueError(f"a summary has 1 to {MAX_SUMMARY} characters")
    return text


Redacted = Annotated[str, AfterValidator(clean)]
# The length is checked after cleaning, which can leave nothing.
Summary = Annotated[Redacted, AfterValidator(fits)]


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
            fits(self.summary)
        return self


class TicketPayload(BaseModel):
    """What the manager approves. For a draft from a message, the building, unit and
    resident come from the message record, never from the model."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    # Empty when a person asked for the ticket without a message.
    message_id: str | None
    building: str
    unit_id: str
    # Empty when the manager asked, for example after a phone call.
    resident_id: str | None
    category: TicketCategory
    priority: Priority
    summary: Summary
    # The user who asked, when there is no message.
    requested_by: str | None = None


class Action(BaseModel):
    action_id: str
    payload: TicketPayload
    status: Status
    decided_by: str | None
