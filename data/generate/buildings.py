import random
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

VARIANT_SHARE = 0.15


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


def unknown_units(building: Building) -> tuple[Unit, ...]:
    """Units that do not exist in the building (SI-05)."""
    block = building.blocks[0]
    return (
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
