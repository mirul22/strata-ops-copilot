import datetime as dt
import re
from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from ingest.csv_io import read_rows
from ingest.models import (
    ContractorEntry,
    ContractorInput,
    QuarantineRow,
    Result,
    SourceStats,
    invalid_fields,
)
from ingest.units import parse_date

REQUIRED = ("trade", "phone")


def name_key(name: str) -> str:
    """Company name without case, punctuation or the Sdn Bhd suffix."""
    words = re.sub(r"[^a-z0-9 ]", "", name.lower()).split()
    return " ".join(w for w in words if w not in {"sdn", "bhd"})


def check_row(
    row: dict[str, str], as_of: dt.date
) -> tuple[ContractorEntry | None, list[str]]:
    """Missing required fields quarantine the row. Expiry only flags it: the
    office still needs to see the contractor to renew or replace them."""
    try:
        raw = ContractorInput.model_validate(row)
    except ValidationError as error:
        return None, [invalid_fields(error)]
    reasons = [f"missing {field}" for field in REQUIRED if not row[field].strip()]
    licence, _ = parse_date(raw.licence_expiry)
    insurance, _ = parse_date(raw.insurance_expiry)
    if licence is None:
        reasons.append("invalid licence_expiry")
    if insurance is None:
        reasons.append("invalid insurance_expiry")
    if reasons or licence is None or insurance is None:
        return None, reasons
    try:
        entry = ContractorEntry(
            **raw.model_dump(exclude={"licence_expiry", "insurance_expiry"}),
            licence_expiry=licence,
            insurance_expiry=insurance,
        )
    except ValidationError as error:
        return None, [invalid_fields(error)]
    flags = [
        f"{label} expired"
        for label, day in (("licence", licence), ("insurance", insurance))
        if day < as_of
    ]
    entry.flags = "; ".join(flags)
    return entry, []


def flag_duplicates(entries: list[ContractorEntry], stats: SourceStats) -> None:
    """A later row with the same phone or company name points to the first one.
    Nothing is removed: the office decides which record to keep."""
    first: dict[str, str] = {}
    groups: set[str] = set()
    for entry in entries:
        keys = (f"phone:{entry.phone}", f"name:{name_key(entry.name)}")
        original = next((first[k] for k in keys if k in first), "")
        if original:
            entry.duplicate_of = original
            groups.add(original)
        for key in keys:
            first.setdefault(key, entry.contractor_id)
    stats.duplicate_groups = len(groups)
    stats.duplicate_rows = len(groups) + sum(bool(e.duplicate_of) for e in entries)


def ingest_contractors(path: Path, as_of: dt.date) -> Result[ContractorEntry]:
    stats = SourceStats(source=path.name)
    clean: list[ContractorEntry] = []
    quarantine: list[QuarantineRow] = []
    reasons: Counter[str] = Counter()
    for row in read_rows(path):
        stats.rows += 1
        entry, problems = check_row(row, as_of)
        if entry is None:
            reasons.update(problems)
            quarantine.append(
                QuarantineRow.from_row(path.name, row, "contractor_id", problems)
            )
            continue
        clean.append(entry)
    flag_duplicates(clean, stats)
    stats.clean = len(clean)
    stats.quarantined = len(quarantine)
    stats.reasons = dict(reasons)
    flags: Counter[str] = Counter()
    for entry in clean:
        flags.update(f for f in entry.flags.split("; ") if f)
        flags["likely duplicate"] += bool(entry.duplicate_of)
    stats.flags = {k: v for k, v in flags.items() if v}
    return Result(clean, quarantine, stats)
