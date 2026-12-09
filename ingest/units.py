import datetime as dt
import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pydantic import ValidationError

from ingest.csv_io import read_rows
from ingest.models import QuarantineRow, Result, SourceStats, UnitRow, invalid_fields

UNIT_LABEL = re.compile(r"(?:Blk\s+)?([A-Z])-?\s*(\d{1,2})-(\d{1,2})")
ISO_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
SHORT_DATE = re.compile(r"(\d{2})-([A-Za-z]{3})-(\d{2})")
# Fixed list so parsing does not depend on the computer's locale.
MONTHS = (
    "jan",
    "feb",
    "mar",
    "apr",
    "may",
    "jun",
    "jul",
    "aug",
    "sep",
    "oct",
    "nov",
    "dec",
)

KnownUnits = set[tuple[str, str]]


def normalise_unit_label(label: str) -> str | None:
    match = UNIT_LABEL.fullmatch(label.strip())
    if not match:
        return None
    block, floor, number = match.groups()
    return f"{block}-{int(floor):02}-{int(number):02}"


def parse_date(text: str) -> tuple[dt.date | None, bool]:
    """Return the date and whether it had to be reformatted from DD-Mon-YY."""
    text = text.strip()
    try:
        if match := ISO_DATE.fullmatch(text):
            year, month, day = map(int, match.groups())
            return dt.date(year, month, day), False
        if match := SHORT_DATE.fullmatch(text):
            day_text, month_text, year_text = match.groups()
            month = MONTHS.index(month_text.lower()) + 1
            return dt.date(2000 + int(year_text), month, int(day_text)), True
    except ValueError:
        return None, False
    return None, False


def parse_amount(text: str) -> tuple[Decimal | None, str]:
    """Return the amount, or the reason it cannot be used."""
    if not text.strip():
        return None, "missing amount"
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None, "invalid amount"
    if not value.is_finite():
        return None, "invalid amount"
    if value <= 0:
        return None, "negative amount"
    return value, ""


def ingest_units(path: Path) -> Result[UnitRow]:
    stats = SourceStats(source=path.name)
    clean: list[UnitRow] = []
    quarantine: list[QuarantineRow] = []
    reasons: Counter[str] = Counter()
    for row in read_rows(path):
        stats.rows += 1
        try:
            clean.append(UnitRow.model_validate(row))
        except ValidationError as error:
            reason = invalid_fields(error)
            reasons[reason] += 1
            quarantine.append(
                QuarantineRow.from_row(path.name, row, "unit_id", [reason])
            )
    stats.clean = len(clean)
    stats.quarantined = len(quarantine)
    stats.reasons = dict(reasons)
    return Result(clean, quarantine, stats)


def known_units(units: list[UnitRow]) -> KnownUnits:
    return {(u.building, u.unit_id) for u in units}
