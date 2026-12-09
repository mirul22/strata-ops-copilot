import csv
import itertools
import random
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

SEED = 42
OUT_DIR = Path(__file__).parent / "out"

VARIANT_SHARE = 0.15
TENANT_SHARE = 0.25
SHARED_OWNER_COUNT = 3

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
    Building("MER", "Residensi Meranti", ("A", "B"), 20, 8, 320),
    Building("CEM", "Residensi Cempaka", ("A", "B", "C"), 14, 5, 210),
    Building("SER", "Residensi Seroja", ("A",), 10, 9, 90),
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


def write_csv(path: Path, rows: Sequence[Unit | Resident | AnswerKeyRow]) -> None:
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


if __name__ == "__main__":
    main()
