from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from ingest.csv_io import read_rows
from ingest.models import (
    QuarantineRow,
    ResidentEntry,
    ResidentInput,
    Result,
    SourceStats,
    invalid_fields,
)
from ingest.units import KnownUnits, normalise_unit_label


def check_row(
    row: dict[str, str], known: KnownUnits
) -> tuple[ResidentEntry | None, list[str]]:
    try:
        raw = ResidentInput.model_validate(row)
    except ValidationError as error:
        return None, [invalid_fields(error)]
    unit_id = normalise_unit_label(raw.unit_label)
    if unit_id is None:
        return None, ["unparseable unit"]
    if (raw.building, unit_id) not in known:
        return None, ["unknown unit"]
    return ResidentEntry(**raw.model_dump(), unit_id=unit_id), []


def multi_building_ids(entries: list[ResidentEntry]) -> list[str]:
    buildings: dict[str, set[str]] = {}
    for entry in entries:
        buildings.setdefault(entry.resident_id, set()).add(entry.building)
    return sorted(rid for rid, codes in buildings.items() if len(codes) > 1)


def ingest_residents(path: Path, known: KnownUnits) -> Result[ResidentEntry]:
    stats = SourceStats(source=path.name)
    clean: list[ResidentEntry] = []
    quarantine: list[QuarantineRow] = []
    reasons: Counter[str] = Counter()
    for row in read_rows(path):
        stats.rows += 1
        entry, problems = check_row(row, known)
        if entry is None:
            reasons.update(problems)
            quarantine.append(
                QuarantineRow.from_row(path.name, row, "resident_id", problems)
            )
            continue
        clean.append(entry)
        stats.labels_normalised += entry.unit_id != entry.unit_label
    stats.clean = len(clean)
    stats.quarantined = len(quarantine)
    stats.reasons = dict(reasons)
    stats.multi_building_residents = multi_building_ids(clean)
    return Result(clean, quarantine, stats)
