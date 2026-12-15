import datetime as dt
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

EntryType = Literal["charge", "payment"]


class UnitRow(BaseModel):
    building: str
    unit_id: str = Field(pattern=r"^[A-Z]-\d{2}-\d{2}$")
    block: str
    floor: int
    number: int


class ResidentInput(BaseModel):
    resident_id: str
    building: str
    unit_label: str
    role: Literal["owner", "tenant"]
    name: str
    ic_number: str
    phone: str


class ResidentEntry(ResidentInput):
    unit_id: str


class LedgerInput(BaseModel):
    row_id: str
    unit_label: str
    entry_type: EntryType
    period: str
    date: str
    amount: str


class LedgerEntry(BaseModel):
    row_id: str
    building: str
    unit_id: str
    unit_label: str
    entry_type: EntryType
    period: str
    date: dt.date
    amount: Decimal = Field(gt=0)
    duplicate_group: str = ""


Trade = Literal["lift", "plumbing", "electrical", "cleaning", "pest", "landscaping"]
TicketCategory = Trade | Literal["noise", "parking"]


class ContractorInput(BaseModel):
    contractor_id: str
    name: str = Field(min_length=1)
    trade: str
    contact_name: str
    phone: str
    email: str
    buildings: str
    licence_expiry: str
    insurance_expiry: str


class ContractorEntry(BaseModel):
    contractor_id: str
    name: str
    trade: Trade
    contact_name: str
    phone: str
    email: str
    buildings: str
    licence_expiry: dt.date
    insurance_expiry: dt.date
    flags: str = ""
    duplicate_of: str = ""


class TicketInput(BaseModel):
    ticket_id: str
    building: str
    unit_label: str
    resident_id: str
    category: TicketCategory
    summary: str
    priority: Literal["low", "medium", "high"]
    status: Literal["open", "in_progress", "closed"]
    opened_on: str
    closed_on: str
    contractor_id: str


class TicketEntry(BaseModel):
    ticket_id: str
    building: str
    unit_id: str
    unit_label: str
    resident_id: str
    category: TicketCategory
    summary: str
    priority: str
    status: str
    opened_on: dt.date
    closed_on: dt.date | None
    contractor_id: str


class MessageInput(BaseModel):
    message_id: str
    channel: Literal["email", "whatsapp"]
    sent_at: dt.datetime
    sender_role: Literal["resident", "manager"]
    resident_id: str | None
    building: str
    unit_id: str
    subject: str
    body: str


class MessageEntry(MessageInput):
    """Subject and body hold the redacted text only."""

    ic_redacted: int = 0
    phones_redacted: int = 0


class QuarantineRow(BaseModel):
    source: str
    row_id: str
    reasons: str
    unit_label: str
    date: str = ""
    amount: str = ""

    @classmethod
    def from_row(
        cls, source: str, row: dict[str, str], id_key: str, reasons: list[str]
    ) -> "QuarantineRow":
        """Copies only the id and the fields that explain the reason."""
        return cls(
            source=source,
            row_id=row.get(id_key, ""),
            reasons="; ".join(reasons),
            unit_label=row.get("unit_label", ""),
            date=row.get("date", ""),
            amount=row.get("amount", ""),
        )


class SourceStats(BaseModel):
    source: str
    rows: int = 0
    clean: int = 0
    quarantined: int = 0
    labels_normalised: int = 0
    dates_reformatted: int = 0
    duplicate_groups: int = 0
    duplicate_rows: int = 0
    multi_building_residents: list[str] = []
    reasons: dict[str, int] = {}
    flags: dict[str, int] = {}
    ic_redacted: int = 0
    phones_redacted: int = 0


@dataclass
class Result[T]:
    clean: list[T]
    quarantine: list[QuarantineRow]
    stats: SourceStats


def invalid_fields(error: ValidationError) -> str:
    fields = sorted({str(problem["loc"][0]) for problem in error.errors()})
    return "invalid " + ", ".join(fields)
