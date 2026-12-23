"""The office's records, read once from the files that `python -m ingest` writes."""

import datetime as dt
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from ingest.csv_io import read_rows
from ingest.models import EntryType, LedgerEntry, QuarantineRow, TicketEntry
from ingest.units import normalise_unit_label

INGEST_OUT = Path(__file__).parents[2] / "ingest" / "out"

Unit = tuple[str, str]


class UnknownUnit(Exception):
    pass


class LeftOutRow(BaseModel):
    """Its date and amount are not repeated, because ingest could not trust them. The
    office can find the row by its id."""

    row_id: str
    reasons: str


class PossibleDuplicate(BaseModel):
    entry_type: EntryType
    row_ids: list[str]
    extra: Decimal


class Arrears(BaseModel):
    """Charges minus payments, so a negative balance is money in advance."""

    building: str
    unit_id: str
    balance: Decimal
    last_entry: dt.date | None
    left_out: list[LeftOutRow]
    left_out_rows_of_unknown_units: int
    possible_duplicates: list[PossibleDuplicate]


class Ticket(BaseModel):
    ticket_id: str
    source: Literal["office", "agent"]
    category: str
    priority: str
    status: str
    summary: str
    opened_on: dt.date
    closed_on: dt.date | None


class Records:
    def __init__(
        self,
        units: set[Unit],
        ledger: list[LedgerEntry],
        quarantine: list[QuarantineRow],
        tickets: list[TicketEntry],
    ) -> None:
        self.units = units
        self._ledger: dict[Unit, list[LedgerEntry]] = defaultdict(list)
        self._left_out: dict[Unit, list[LeftOutRow]] = defaultdict(list)
        self._unknown_units: Counter[str] = Counter()
        self._tickets: dict[Unit, list[TicketEntry]] = defaultdict(list)
        for entry in ledger:
            self._ledger[entry.building, entry.unit_id].append(entry)
        for ticket in tickets:
            self._tickets[ticket.building, ticket.unit_id].append(ticket)
        for row in quarantine:
            if row.source.startswith("ledger_"):
                self._add_left_out(row)

    def _add_left_out(self, row: QuarantineRow) -> None:
        building = row.source.removeprefix("ledger_").removesuffix(".csv")
        unit = (building, normalise_unit_label(row.unit_label) or "")
        if unit in self.units:
            left_out = LeftOutRow(row_id=row.row_id, reasons=row.reasons)
            self._left_out[unit].append(left_out)
        else:
            self._unknown_units[building] += 1

    def check(self, unit: Unit) -> None:
        if unit not in self.units:
            raise UnknownUnit

    def arrears(self, unit: Unit) -> Arrears:
        self.check(unit)
        entries = self._ledger.get(unit, [])
        building, unit_id = unit
        return Arrears(
            building=building,
            unit_id=unit_id,
            balance=sum((signed(entry) for entry in entries), Decimal("0.00")),
            last_entry=max((entry.date for entry in entries), default=None),
            left_out=self._left_out.get(unit, []),
            left_out_rows_of_unknown_units=self._unknown_units[building],
            possible_duplicates=possible_duplicates(entries),
        )

    def old_tickets(self, unit: Unit) -> list[Ticket]:
        self.check(unit)
        return [
            Ticket(source="office", **ticket.model_dump())
            for ticket in self._tickets.get(unit, [])
        ]


def signed(entry: LedgerEntry) -> Decimal:
    return entry.amount if entry.entry_type == "charge" else -entry.amount


def possible_duplicates(entries: list[LedgerEntry]) -> list[PossibleDuplicate]:
    groups: dict[str, list[LedgerEntry]] = defaultdict(list)
    for entry in entries:
        if entry.duplicate_group:
            groups[entry.duplicate_group].append(entry)
    return [
        PossibleDuplicate(
            entry_type=group[0].entry_type,
            row_ids=[entry.row_id for entry in group],
            extra=group[0].amount * (len(group) - 1),
        )
        for group in groups.values()
    ]


def load(folder: Path = INGEST_OUT) -> Records:
    try:
        units = read_rows(folder / "units.csv")
        ledger = read_rows(folder / "ledger.csv")
        quarantine = read_rows(folder / "quarantine.csv")
        tickets = read_rows(folder / "tickets.csv")
    except FileNotFoundError as error:
        raise SystemExit(
            f"{error.filename} is missing. Run python -m ingest first."
        ) from None
    return Records(
        {(row["building"], row["unit_id"]) for row in units},
        [LedgerEntry.model_validate(row) for row in ledger],
        [QuarantineRow.model_validate(row) for row in quarantine],
        [
            TicketEntry.model_validate(row | {"closed_on": row["closed_on"] or None})
            for row in tickets
        ],
    )
