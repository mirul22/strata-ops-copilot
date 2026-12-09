import random
import re
from collections import Counter
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest

from data.generate.buildings import BUILDINGS, Unit
from data.generate.ledger import (
    ISSUE_SHARES,
    LEDGER_MONTHS,
    LedgerKeyRow,
    LedgerRow,
    clean_entries,
    take,
)
from data.tests.conftest import Ledgers

CANONICAL = re.compile(r"[A-Z]-\d{2}-\d{2}")


def planted(
    ledgers: Ledgers, issue_id: str
) -> Iterator[tuple[LedgerRow, LedgerKeyRow]]:
    for rows, key in ledgers.values():
        by_id = {r.row_id: r for r in rows}
        for k in key:
            if k.issue_id == issue_id:
                yield by_id[k.row_id], k


def known_ids(units: list[Unit], building: str) -> set[str]:
    return {u.unit_id for u in units if u.building == building}


def test_planted_counts_match_shares(ledgers: Ledgers) -> None:
    for rows, key in ledgers.values():
        counts = Counter(k.issue_id for k in key)
        clean_rows = len(rows) - counts["SI-02"] - counts["SI-05"]
        for issue_id, share in ISSUE_SHARES.items():
            assert counts[issue_id] == round(share * clean_rows)


def test_planted_share_is_about_15_percent(ledgers: Ledgers) -> None:
    rows = sum(len(r) for r, _ in ledgers.values())
    planted_rows = sum(len(k) for _, k in ledgers.values())
    assert 0.13 <= planted_rows / rows <= 0.17


def test_row_ids_are_unique_across_buildings(ledgers: Ledgers) -> None:
    ids = [r.row_id for rows, _ in ledgers.values() for r in rows]
    assert len(set(ids)) == len(ids)


def test_si01_rows_have_a_variant_of_the_true_unit(ledgers: Ledgers) -> None:
    found = list(planted(ledgers, "SI-01"))
    assert found
    for row, key in found:
        assert not CANONICAL.fullmatch(row.unit_label)
        block, floor, number = re.findall(r"[A-Z](?![a-z])|\d+", row.unit_label)
        assert key.unit_id == f"{block}-{int(floor):02}-{int(number):02}"


def test_si02_rows_repeat_another_payment(ledgers: Ledgers) -> None:
    total = 0
    for rows, key in ledgers.values():
        by_id = {r.row_id: r for r in rows}
        seen = Counter((r.unit_label, r.period, r.date, r.amount) for r in rows)
        for k in key:
            if k.issue_id != "SI-02":
                continue
            row = by_id[k.row_id]
            assert row.entry_type == "payment"
            assert seen[(row.unit_label, row.period, row.date, row.amount)] == 2
            total += 1
    assert total


def test_si03_rows_have_negative_or_empty_amount(ledgers: Ledgers) -> None:
    found = list(planted(ledgers, "SI-03"))
    assert found
    assert {r.amount == "" or r.amount.startswith("-") for r, _ in found} == {True}
    assert {r.amount == "" for r, _ in found} == {True, False}


def test_si04_rows_do_not_have_an_iso_date(ledgers: Ledgers) -> None:
    found = list(planted(ledgers, "SI-04"))
    assert found
    for row, _ in found:
        with pytest.raises(ValueError):
            date.fromisoformat(row.date)


def test_si05_rows_name_a_unit_that_does_not_exist(
    ledgers: Ledgers, units: list[Unit]
) -> None:
    found = list(planted(ledgers, "SI-05"))
    assert found
    for row, key in found:
        assert row.unit_label not in known_ids(units, key.building)
        assert key.unit_id == ""


def test_unplanted_rows_are_clean(ledgers: Ledgers, units: list[Unit]) -> None:
    for code, (rows, key) in ledgers.items():
        planted_ids = {k.row_id for k in key}
        known = known_ids(units, code)
        for row in rows:
            if row.row_id in planted_ids:
                continue
            assert row.unit_label in known
            assert date.fromisoformat(row.date).year == 2026
            assert Decimal(row.amount) > 0


def test_exact_duplicates_are_only_the_si02_pairs(ledgers: Ledgers) -> None:
    for rows, key in ledgers.values():
        seen = Counter(
            (r.unit_label, r.entry_type, r.period, r.date, r.amount) for r in rows
        )
        duplicated_groups = sum(1 for n in seen.values() if n > 1)
        assert duplicated_groups == sum(1 for k in key if k.issue_id == "SI-02")


def test_every_unit_charged_every_month(units: list[Unit]) -> None:
    building = BUILDINGS[2]
    entries = clean_entries(building, units, random.Random(1))
    charges = Counter(e.unit.unit_id for e in entries if e.entry_type == "charge")
    assert len(charges) == 90
    assert set(charges.values()) == {LEDGER_MONTHS}


def test_arrears_exist_for_some_units_but_most_owe_nothing(
    units: list[Unit],
) -> None:
    entries = clean_entries(BUILDINGS[0], units, random.Random(1))
    balance: Counter[str] = Counter()
    for e in entries:
        sign = 1 if e.entry_type == "charge" else -1
        balance[e.unit.unit_id] += sign * int(Decimal(e.amount_text) * 100)
    owing = sum(1 for amount in balance.values() if amount > 0)
    assert 0.10 <= owing / len(balance) <= 0.40


def test_plant_more_rows_than_eligible_raises() -> None:
    with pytest.raises(ValueError, match="cannot plant 4 rows"):
        take({0, 1, 2}, [0, 1, 2], 4, random.Random(1))
