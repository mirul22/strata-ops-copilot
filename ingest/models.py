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


@dataclass
class Result[T]:
    clean: list[T]
    quarantine: list[QuarantineRow]
    stats: SourceStats


def invalid_fields(error: ValidationError) -> str:
    fields = sorted({str(problem["loc"][0]) for problem in error.errors()})
    return "invalid " + ", ".join(fields)
