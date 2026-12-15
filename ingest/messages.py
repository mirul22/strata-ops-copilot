import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from ingest.models import (
    MessageEntry,
    MessageInput,
    QuarantineRow,
    ResidentEntry,
    Result,
    SourceStats,
    invalid_fields,
)
from ingest.units import KnownUnits
from rag.redact import redact_counted

Links = set[tuple[str, str, str]]


def resident_links(residents: Sequence[ResidentEntry]) -> Links:
    return {(r.resident_id, r.building, r.unit_id) for r in residents}


def check_row(
    row: dict[str, object], known: KnownUnits, links: Links
) -> tuple[MessageEntry | None, list[str]]:
    try:
        raw = MessageInput.model_validate(row)
    except ValidationError as error:
        return None, [invalid_fields(error)]
    reasons: list[str] = []
    if (raw.building, raw.unit_id) not in known:
        reasons.append("unknown unit")
    if raw.sender_role == "resident":
        if (raw.resident_id or "", raw.building, raw.unit_id) not in links:
            reasons.append("resident not linked to unit")
    elif raw.resident_id:
        reasons.append("manager message with a resident id")
    if reasons:
        return None, reasons
    subject, subject_ics, subject_phones = redact_counted(raw.subject)
    body, body_ics, body_phones = redact_counted(raw.body)
    fields = raw.model_dump(exclude={"subject", "body"})
    return MessageEntry(
        **fields,
        subject=subject,
        body=body,
        ic_redacted=subject_ics + body_ics,
        phones_redacted=subject_phones + body_phones,
    ), []


def quarantine_row(
    source: str, row: dict[str, object], reasons: list[str]
) -> QuarantineRow:
    """Only the id and unit: the message text may hold personal data."""
    return QuarantineRow(
        source=source,
        row_id=str(row.get("message_id", "")),
        reasons="; ".join(reasons),
        unit_label=str(row.get("unit_id", "")),
    )


def ingest_messages(
    path: Path, known: KnownUnits, links: Links
) -> Result[MessageEntry]:
    """IC and phone numbers are masked before anything is written, so the raw
    text never leaves data/out."""
    stats = SourceStats(source=path.name)
    clean: list[MessageEntry] = []
    quarantine: list[QuarantineRow] = []
    reasons: Counter[str] = Counter()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        stats.rows += 1
        row = json.loads(line)
        entry, problems = check_row(row, known, links)
        if entry is None:
            reasons.update(problems)
            quarantine.append(quarantine_row(path.name, row, problems))
            continue
        clean.append(entry)
        stats.ic_redacted += entry.ic_redacted
        stats.phones_redacted += entry.phones_redacted
    stats.clean = len(clean)
    stats.quarantined = len(quarantine)
    stats.reasons = dict(reasons)
    return Result(clean, quarantine, stats)


def write_messages(path: Path, entries: Sequence[MessageEntry]) -> None:
    lines = [entry.model_dump_json() for entry in entries]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
