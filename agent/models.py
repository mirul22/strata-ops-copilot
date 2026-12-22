from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from ingest.models import TicketCategory
from rag.redact import redact

CREATE_TICKET = "create_ticket"
Priority = Literal["high", "medium", "low"]
Status = Literal["pending", "approved", "applied", "rejected"]
Redacted = Annotated[str, AfterValidator(redact)]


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
    summary: Redacted = Field(min_length=1, max_length=300)


class Action(BaseModel):
    action_id: str
    payload: TicketPayload
    status: Status
    decided_by: str | None
