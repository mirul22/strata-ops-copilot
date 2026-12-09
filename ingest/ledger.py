from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from ingest.csv_io import read_rows
from ingest.models import (
    LedgerEntry,
    LedgerInput,
    QuarantineRow,
    Result,
    SourceStats,
    invalid_fields,
)
from ingest.units import KnownUnits, normalise_unit_label, parse_amount, parse_date


@dataclass
class Checked:
    entry: LedgerEntry | None
    reasons: list[str]
    reformatted: bool = False


def check_row(row: dict[str, str], building: str, known: KnownUnits) -> Checked:
    try:
        raw = LedgerInput.model_validate(row)
    except ValidationError as error:
        return Checked(None, [invalid_fields(error)])

    reasons: list[str] = []
    unit_id = normalise_unit_label(raw.unit_label)
    if unit_id is None:
        reasons.append("unparseable unit")
    elif (building, unit_id) not in known:
        reasons.append("unknown unit")
    amount, amount_reason = parse_amount(raw.amount)
    if amount_reason:
        reasons.append(amount_reason)
    day, reformatted = parse_date(raw.date)
    if day is None:
        reasons.append("invalid date" if raw.date.strip() else "missing date")
    if reasons or unit_id is None or amount is None or day is None:
        return Checked(None, reasons)

    entry = LedgerEntry(
        row_id=raw.row_id,
        building=building,
        unit_id=unit_id,
        unit_label=raw.unit_label,
        entry_type=raw.entry_type,
        period=raw.period,
        date=day,
        amount=amount,
    )
    return Checked(entry, [], reformatted)


def flag_duplicates(
    entries: list[LedgerEntry], building: str, stats: SourceStats
) -> None:
    """Mark exact repeats with a shared group id. Nothing is removed."""
    groups: dict[tuple[object, ...], list[LedgerEntry]] = {}
    for entry in entries:
        key = (entry.unit_id, entry.entry_type, entry.period, entry.date, entry.amount)
        groups.setdefault(key, []).append(entry)
    for members in (m for m in groups.values() if len(m) > 1):
        stats.duplicate_groups += 1
        stats.duplicate_rows += len(members)
        for entry in members:
            entry.duplicate_group = f"{building}-D{stats.duplicate_groups:03}"


def ingest_ledger(path: Path, building: str, known: KnownUnits) -> Result[LedgerEntry]:
    stats = SourceStats(source=path.name)
    clean: list[LedgerEntry] = []
    quarantine: list[QuarantineRow] = []
    reasons: Counter[str] = Counter()
    for row in read_rows(path):
        stats.rows += 1
        checked = check_row(row, building, known)
        if checked.entry is None:
            reasons.update(checked.reasons)
            quarantine.append(
                QuarantineRow.from_row(path.name, row, "row_id", checked.reasons)
            )
            continue
        clean.append(checked.entry)
        stats.labels_normalised += checked.entry.unit_id != checked.entry.unit_label
        stats.dates_reformatted += checked.reformatted
    stats.clean = len(clean)
    stats.quarantined = len(quarantine)
    stats.reasons = dict(reasons)
    flag_duplicates(clean, building, stats)
    return Result(clean, quarantine, stats)
