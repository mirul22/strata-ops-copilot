from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from ingest.csv_io import read_rows
from ingest.models import (
    QuarantineRow,
    Result,
    SourceStats,
    TicketEntry,
    TicketInput,
    invalid_fields,
)
from ingest.units import KnownUnits, normalise_unit_label, parse_date


def check_row(
    row: dict[str, str], known: KnownUnits, contractors: set[str]
) -> tuple[TicketEntry | None, list[str]]:
    try:
        raw = TicketInput.model_validate(row)
    except ValidationError as error:
        return None, [invalid_fields(error)]
    reasons: list[str] = []
    unit_id = normalise_unit_label(raw.unit_label)
    if unit_id is None:
        reasons.append("unparseable unit")
    elif (raw.building, unit_id) not in known:
        reasons.append("unknown unit")
    if raw.contractor_id and raw.contractor_id not in contractors:
        reasons.append("unknown contractor")
    opened, _ = parse_date(raw.opened_on)
    if opened is None:
        reasons.append("invalid opened_on")
    closed, _ = parse_date(raw.closed_on) if raw.closed_on.strip() else (None, False)
    if raw.closed_on.strip() and closed is None:
        reasons.append("invalid closed_on")
    if reasons or unit_id is None or opened is None:
        return None, reasons
    fields = raw.model_dump(exclude={"opened_on", "closed_on"})
    return TicketEntry(
        **fields, unit_id=unit_id, opened_on=opened, closed_on=closed
    ), []


def ingest_tickets(
    path: Path, known: KnownUnits, contractors: set[str]
) -> Result[TicketEntry]:
    """Contractors are the clean contractor ids, so a ticket assigned to a
    quarantined contractor is quarantined too."""
    stats = SourceStats(source=path.name)
    clean: list[TicketEntry] = []
    quarantine: list[QuarantineRow] = []
    reasons: Counter[str] = Counter()
    for row in read_rows(path):
        stats.rows += 1
        entry, problems = check_row(row, known, contractors)
        if entry is None:
            reasons.update(problems)
            quarantine.append(
                QuarantineRow.from_row(path.name, row, "ticket_id", problems)
            )
            continue
        clean.append(entry)
        stats.labels_normalised += entry.unit_id != entry.unit_label
    stats.clean = len(clean)
    stats.quarantined = len(quarantine)
    stats.reasons = dict(reasons)
    return Result(clean, quarantine, stats)
