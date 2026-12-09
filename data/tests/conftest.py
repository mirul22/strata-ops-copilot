import random

import pytest

from data.generate import (
    BUILDINGS,
    SEED,
    AnswerKeyRow,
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
def generated(
    units: list[Unit], names: Names
) -> tuple[list[Resident], list[AnswerKeyRow]]:
    return generate_residents(units, names, random.Random(SEED))


@pytest.fixture
def residents(generated: tuple[list[Resident], list[AnswerKeyRow]]) -> list[Resident]:
    return generated[0]


@pytest.fixture
def answer_key(
    generated: tuple[list[Resident], list[AnswerKeyRow]],
) -> list[AnswerKeyRow]:
    return generated[1]
