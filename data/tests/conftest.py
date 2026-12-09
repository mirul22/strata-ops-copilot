import random

import pytest

from data.generate import (
    BUILDINGS,
    SEED,
    Names,
    Resident,
    Unit,
    generate_residents,
    generate_units,
    load_names,
)


@pytest.fixture
def units() -> list[Unit]:
    return generate_units(BUILDINGS)


@pytest.fixture
def names() -> Names:
    return load_names()


@pytest.fixture
def residents(units: list[Unit], names: Names) -> list[Resident]:
    return generate_residents(units, names, random.Random(SEED))
