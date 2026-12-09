import random
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal

from data.generate.buildings import Building, Unit, unit_variant

LEDGER_YEAR = 2026
LEDGER_MONTHS = 11
LEDGER_END = date(LEDGER_YEAR, LEDGER_MONTHS, 30)
ON_TIME_SHARE = 0.75
LATE_SHARE = 0.15
ISSUE_SHARES = {
    "SI-01": 0.07,
    "SI-02": 0.02,
    "SI-03": 0.02,
    "SI-04": 0.03,
    "SI-05": 0.01,
}
MONTH_ABBREVIATIONS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)  # fmt: skip


@dataclass
class Entry:
    unit: Unit
    entry_type: str
    period: str
    day: date
    label: str
    date_text: str
    amount_text: str
    issue: str = ""


@dataclass(frozen=True)
class LedgerRow:
    row_id: str
    unit_label: str
    entry_type: str
    period: str
    date: str
    amount: str


@dataclass(frozen=True)
class LedgerKeyRow:
    row_id: str
    issue_id: str
    building: str
    unit_id: str


def new_entry(
    unit: Unit, entry_type: str, billed: date, day: date, amount: Decimal
) -> Entry:
    return Entry(
        unit=unit,
        entry_type=entry_type,
        period=f"{billed.year}-{billed.month:02}",
        day=day,
        label=unit.unit_id,
        date_text=day.isoformat(),
        amount_text=f"{amount:.2f}",
    )


def clean_entries(
    building: Building, units: Sequence[Unit], rng: random.Random
) -> list[Entry]:
    entries: list[Entry] = []
    for unit in units:
        if unit.building != building.code:
            continue
        profile = rng.random()
        late = ON_TIME_SHARE <= profile < ON_TIME_SHARE + LATE_SHARE
        skipped: set[int] = set()
        if profile >= ON_TIME_SHARE + LATE_SHARE:
            skipped = set(rng.sample(range(1, LEDGER_MONTHS + 1), rng.randint(2, 5)))
        for month in range(1, LEDGER_MONTHS + 1):
            billed = date(LEDGER_YEAR, month, 1)
            charge = building.monthly_charge
            entries.append(new_entry(unit, "charge", billed, billed, charge))
            if month in skipped:
                continue
            days = rng.randint(20, 75) if late else rng.randint(1, 10)
            paid = billed + timedelta(days=days)
            if paid <= LEDGER_END:
                entries.append(new_entry(unit, "payment", billed, paid, charge))
    return entries


def take(
    free: set[int], candidates: Sequence[int], count: int, rng: random.Random
) -> list[int]:
    """Pick rows to plant an issue in, so no row gets two issues."""
    pool = sorted(i for i in candidates if i in free)
    if count > len(pool):
        raise ValueError(f"cannot plant {count} rows, only {len(pool)} are eligible")
    chosen = rng.sample(pool, count)
    free.difference_update(chosen)
    return chosen


def plant_variant_labels(
    entries: list[Entry], chosen: Sequence[int], rng: random.Random
) -> None:
    for i in chosen:
        entries[i].label = unit_variant(entries[i].unit, rng)
        entries[i].issue = "SI-01"


def plant_bad_amounts(entries: list[Entry], chosen: Sequence[int]) -> None:
    negative = len(chosen) // 2
    for position, i in enumerate(chosen):
        entries[i].amount_text = (
            f"-{entries[i].amount_text}" if position < negative else ""
        )
        entries[i].issue = "SI-03"


def plant_bad_dates(entries: list[Entry], chosen: Sequence[int]) -> None:
    for position, i in enumerate(chosen):
        day = entries[i].day
        entries[i].date_text = (
            "31/02/2026",
            "2026-13-01",
            f"{day.day:02}-{MONTH_ABBREVIATIONS[day.month - 1]}-{day.year % 100:02}",
            "",
        )[position % 4]
        entries[i].issue = "SI-04"


def unknown_unit_payments(
    building: Building, count: int, rng: random.Random
) -> list[Entry]:
    block = building.blocks[0]
    unknown_units = (
        Unit(building.code, "Z-99-9", "Z", 99, 9),
        Unit(
            building.code,
            f"{block}-{building.floors + 1:02}-01",
            block,
            building.floors + 1,
            1,
        ),
        Unit(
            building.code,
            f"{block}-01-{building.units_per_floor + 1:02}",
            block,
            1,
            building.units_per_floor + 1,
        ),
    )
    entries: list[Entry] = []
    seen: set[tuple[str, date]] = set()
    while len(entries) < count:
        month = rng.randint(2, LEDGER_MONTHS)
        billed = date(LEDGER_YEAR, month, 1)
        paid = date(LEDGER_YEAR, month, rng.randint(1, 28))
        unit = rng.choice(unknown_units)
        # Two identical unknown-unit rows would read as an SI-02 duplicate.
        if (unit.unit_id, paid) in seen:
            continue
        seen.add((unit.unit_id, paid))
        entry = new_entry(unit, "payment", billed, paid, building.monthly_charge)
        entry.issue = "SI-05"
        entries.append(entry)
    return entries


def generate_ledger(
    building: Building, units: Sequence[Unit], rng: random.Random
) -> tuple[list[LedgerRow], list[LedgerKeyRow]]:
    entries = clean_entries(building, units, rng)
    counts = {
        issue: round(share * len(entries)) for issue, share in ISSUE_SHARES.items()
    }
    everything = range(len(entries))
    payments = [i for i in everything if entries[i].entry_type == "payment"]
    free = set(everything)
    duplicated = take(free, payments, counts["SI-02"], rng)
    bad_amounts = take(free, payments, counts["SI-03"], rng)
    variants = take(free, everything, counts["SI-01"], rng)
    bad_dates = take(free, everything, counts["SI-04"], rng)

    plant_variant_labels(entries, variants, rng)
    plant_bad_amounts(entries, bad_amounts)
    plant_bad_dates(entries, bad_dates)
    copies = [replace(entries[i], issue="SI-02") for i in duplicated]
    entries += copies + unknown_unit_payments(building, counts["SI-05"], rng)

    entries.sort(key=lambda e: (e.day, e.unit.unit_id, e.entry_type))
    rows: list[LedgerRow] = []
    key: list[LedgerKeyRow] = []
    for number, e in enumerate(entries, start=1):
        row_id = f"{building.code}-{number:05}"
        rows.append(
            LedgerRow(
                row_id, e.label, e.entry_type, e.period, e.date_text, e.amount_text
            )
        )
        if e.issue:
            unit_id = "" if e.issue == "SI-05" else e.unit.unit_id
            key.append(LedgerKeyRow(row_id, e.issue, building.code, unit_id))
    return rows, key
