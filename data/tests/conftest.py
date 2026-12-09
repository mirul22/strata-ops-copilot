import random

import pytest

from data.generate import (
    BUILDINGS,
    SEED,
    AnswerKeyRow,
    LedgerKeyRow,
    LedgerRow,
    Names,
    Resident,
    Unit,
    generate_ledger,
    generate_residents,
    generate_units,
    load_names,
)

Ledgers = dict[str, tuple[list[LedgerRow], list[LedgerKeyRow]]]


@pytest.fixture
def rng() -> random.Random:
    return random.Random(SEED)


@pytest.fixture
def units() -> list[Unit]:
    return generate_units(BUILDINGS)


@pytest.fixture
def names() -> Names:
    return load_names()


@pytest.fixture
def generated(
    units: list[Unit], names: Names, rng: random.Random
) -> tuple[list[Resident], list[AnswerKeyRow]]:
    return generate_residents(units, names, rng)


@pytest.fixture
def residents(generated: tuple[list[Resident], list[AnswerKeyRow]]) -> list[Resident]:
    return generated[0]


@pytest.fixture
def answer_key(
    generated: tuple[list[Resident], list[AnswerKeyRow]],
) -> list[AnswerKeyRow]:
    return generated[1]


@pytest.fixture
def ledgers(
    units: list[Unit],
    generated: tuple[list[Resident], list[AnswerKeyRow]],
    rng: random.Random,
) -> Ledgers:
    """Built after the residents, the same draw order as main."""
    return {b.code: generate_ledger(b, units, rng) for b in BUILDINGS}
