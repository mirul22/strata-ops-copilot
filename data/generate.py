import csv
import itertools
import random
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

SEED = 42
OUT_DIR = Path(__file__).parent / "out"

VARIANT_SHARE = 0.15
TENANT_SHARE = 0.25
SHARED_OWNER_COUNT = 3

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

NAMES_CSV = Path(__file__).parent / "seeds" / "names.csv"
GROUP_WEIGHTS = {"malay": 50, "chinese": 30, "indian": 20}
REQUIRED_PARTS = {
    "malay": ("male", "female"),
    "chinese": ("male", "female", "family"),
    "indian": ("male", "female"),
}
PATRONYMIC = {
    "malay": {"male": "bin", "female": "binti"},
    "indian": {"male": "a/l", "female": "a/p"},
}

Names = dict[str, dict[str, list[str]]]


@dataclass(frozen=True)
class Building:
    code: str
    name: str
    blocks: tuple[str, ...]
    floors: int
    units_per_floor: int
    expected_units: int
    monthly_charge: Decimal

    def __post_init__(self) -> None:
        total = len(self.blocks) * self.floors * self.units_per_floor
        if total != self.expected_units:
            raise ValueError(
                f"{self.name} layout gives {total} units, "
                f"expected {self.expected_units}"
            )


@dataclass(frozen=True)
class Unit:
    building: str
    unit_id: str
    block: str
    floor: int
    number: int


@dataclass(frozen=True)
class Person:
    resident_id: str
    name: str
    ic_number: str
    phone: str


@dataclass(frozen=True)
class Resident:
    resident_id: str
    building: str
    unit_label: str
    role: str
    name: str
    ic_number: str
    phone: str


@dataclass(frozen=True)
class AnswerKeyRow:
    resident_id: str
    building: str
    unit_label: str
    unit_id: str


BUILDINGS = (
    Building("MER", "Residensi Meranti", ("A", "B"), 20, 8, 320, Decimal("280.00")),
    Building(
        "CEM", "Residensi Cempaka", ("A", "B", "C"), 14, 5, 210, Decimal("320.00")
    ),
    Building("SER", "Residensi Seroja", ("A",), 10, 9, 90, Decimal("450.00")),
)


def generate_units(buildings: Sequence[Building]) -> list[Unit]:
    return [
        Unit(b.code, f"{block}-{floor:02}-{number:02}", block, floor, number)
        for b in buildings
        for block in b.blocks
        for floor in range(1, b.floors + 1)
        for number in range(1, b.units_per_floor + 1)
    ]


def unit_label(unit: Unit, rng: random.Random) -> str:
    """The unit as the office types it: canonical, or an SI-01 variant."""
    if rng.random() >= VARIANT_SHARE:
        return unit.unit_id
    return unit_variant(unit, rng)


def unit_variant(unit: Unit, rng: random.Random) -> str:
    return rng.choice(
        (
            f"{unit.block}-{unit.floor}-{unit.number}",
            f"{unit.block}{unit.floor}-{unit.number:02}",
            f"Blk {unit.block} {unit.floor}-{unit.number}",
        )
    )


def load_names(path: Path = NAMES_CSV) -> Names:
    names: Names = {
        group: {part: [] for part in REQUIRED_PARTS[group]} for group in REQUIRED_PARTS
    }
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            names[row["group"]][row["part"]].append(row["value"])
    for group, parts in names.items():
        for part, values in parts.items():
            if not values:
                raise ValueError(f"{path.name} has no {group} {part} names")
    return names


def build_name(names: Names, rng: random.Random) -> str:
    group = rng.choices(list(GROUP_WEIGHTS), weights=list(GROUP_WEIGHTS.values()))[0]
    pools = names[group]
    gender = rng.choice(("male", "female"))
    given = rng.choice(pools[gender])
    if group == "chinese":
        return f"{rng.choice(pools['family'])} {given}"
    return f"{given} {PATRONYMIC[group][gender]} {rng.choice(pools['male'])}"


def new_person(number: int, names: Names, rng: random.Random) -> Person:
    ic_number = (
        f"{rng.randint(50, 99)}{rng.randint(1, 12):02}{rng.randint(1, 28):02}"
        f"-{rng.randint(1, 14):02}-{rng.randint(1000, 9999)}"
    )
    phone = f"01{rng.randint(0, 9)}-{rng.randint(100, 999)} {rng.randint(1000, 9999)}"
    return Person(
        resident_id=f"R{number:04}",
        name=build_name(names, rng),
        ic_number=ic_number,
        phone=phone,
    )


def pick_shared_owner_units(
    units: Sequence[Unit], rng: random.Random
) -> dict[tuple[str, str], int]:
    """Map unit keys to a group number; units in a group share one owner (SI-06)."""
    groups: dict[tuple[str, str], int] = {}
    for group, first in enumerate(rng.sample(units, SHARED_OWNER_COUNT)):
        groups[(first.building, first.unit_id)] = group
    for group, key in enumerate(list(groups)):
        building = key[0]
        second = rng.choice(
            [
                u
                for u in units
                if u.building != building and (u.building, u.unit_id) not in groups
            ]
        )
        groups[(second.building, second.unit_id)] = group
    return groups


def generate_residents(
    units: Sequence[Unit], names: Names, rng: random.Random
) -> tuple[list[Resident], list[AnswerKeyRow]]:
    shared_groups = pick_shared_owner_units(units, rng)
    shared_owners: dict[int, Person] = {}
    ids = itertools.count(1)
    residents: list[Resident] = []
    answer_key: list[AnswerKeyRow] = []

    def add(person: Person, unit: Unit, role: str) -> None:
        label = unit_label(unit, rng)
        residents.append(
            Resident(
                resident_id=person.resident_id,
                building=unit.building,
                unit_label=label,
                role=role,
                name=person.name,
                ic_number=person.ic_number,
                phone=person.phone,
            )
        )
        answer_key.append(
            AnswerKeyRow(person.resident_id, unit.building, label, unit.unit_id)
        )

    for unit in units:
        group = shared_groups.get((unit.building, unit.unit_id))
        if group is None:
            owner = new_person(next(ids), names, rng)
        else:
            if group not in shared_owners:
                shared_owners[group] = new_person(next(ids), names, rng)
            owner = shared_owners[group]
        add(owner, unit, "owner")
        if rng.random() < TENANT_SHARE:
            add(new_person(next(ids), names, rng), unit, "tenant")
    return residents, answer_key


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


def write_csv(
    path: Path,
    rows: Sequence[Unit | Resident | AnswerKeyRow | LedgerRow | LedgerKeyRow],
) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(asdict(rows[0])), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(asdict(row) for row in rows)


def main(out_dir: Path = OUT_DIR) -> None:
    rng = random.Random(SEED)
    units = generate_units(BUILDINGS)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(out_dir / "units.csv", units)
    residents, answer_key = generate_residents(units, load_names(), rng)
    write_csv(out_dir / "residents.csv", residents)
    write_csv(out_dir / "answer_key.csv", answer_key)
    ledger_key: list[LedgerKeyRow] = []
    for building in BUILDINGS:
        rows, key = generate_ledger(building, units, rng)
        write_csv(out_dir / f"ledger_{building.code}.csv", rows)
        ledger_key += key
    write_csv(out_dir / "answer_key_ledger.csv", ledger_key)


if __name__ == "__main__":
    main()
