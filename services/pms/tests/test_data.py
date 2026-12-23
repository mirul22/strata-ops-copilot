"""Compared with the files themselves, read here without the code under test."""

import csv
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import pytest

from services.pms.data import Records, Unit, UnknownUnit, load

HEADERS = {
    "units.csv": "building,unit_id,block,floor,number",
    "ledger.csv": "row_id,building,unit_id,unit_label,entry_type,period,date,amount,"
    "duplicate_group",
    "quarantine.csv": "source,row_id,reasons,unit_label,date,amount",
    "tickets.csv": "ticket_id,building,unit_id,unit_label,resident_id,category,"
    "summary,priority,status,opened_on,closed_on,contractor_id",
}
UNIT = ("MER", "A-01-01")


def rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def small(folder: Path, **lines: list[str]) -> Records:
    """Two units with the same label in two buildings, and only the rows given."""
    lines = {"units": ["MER,A-01-01,A,1,1", "CEM,A-01-01,A,1,1"]} | lines
    for name, header in HEADERS.items():
        body = [header, *lines.get(name.removesuffix(".csv"), [])]
        (folder / name).write_text("\n".join(body) + "\n", encoding="utf-8")
    return load(folder)


def entry(row_id: str, kind: str, day: str, amount: str, group: str = "") -> str:
    return f"{row_id},MER,A-01-01,A-01-01,{kind},2026-01,{day},{amount},{group}"


@pytest.fixture
def records(files: Path) -> Records:
    return load(files)


def test_balance_of_every_unit_matches_the_ledger_file(
    records: Records, files: Path
) -> None:
    expected: dict[Unit, Decimal] = {
        (row["building"], row["unit_id"]): Decimal(0)
        for row in rows(files / "units.csv")
    }
    for row in rows(files / "ledger.csv"):
        sign = 1 if row["entry_type"] == "charge" else -1
        expected[row["building"], row["unit_id"]] += sign * Decimal(row["amount"])
    assert len(expected) == 620
    assert {unit: records.arrears(unit).balance for unit in expected} == expected


def test_every_left_out_ledger_row_is_reported_once(
    records: Records, files: Path
) -> None:
    expected = Counter(
        row["row_id"]
        for row in rows(files / "quarantine.csv")
        if row["source"].startswith("ledger_") and "unknown unit" not in row["reasons"]
    )
    found = Counter(
        row.row_id for unit in records.units for row in records.arrears(unit).left_out
    )
    assert sum(expected.values()) == 564
    assert found == expected


def test_left_out_rows_of_no_real_unit_are_counted_for_the_building(
    records: Records, files: Path
) -> None:
    expected = Counter(
        row["source"].removeprefix("ledger_").removesuffix(".csv")
        for row in rows(files / "quarantine.csv")
        if row["source"].startswith("ledger_") and "unknown unit" in row["reasons"]
    )
    found = {
        unit[0]: records.arrears(unit).left_out_rows_of_unknown_units
        for unit in records.units
    }
    assert sum(expected.values()) == 133
    assert found == expected


def test_every_possible_duplicate_is_reported_once(
    records: Records, files: Path
) -> None:
    expected: dict[str, list[str]] = defaultdict(list)
    for row in rows(files / "ledger.csv"):
        if row["duplicate_group"]:
            expected[row["duplicate_group"]].append(row["row_id"])
    found = [
        repeat.row_ids
        for unit in records.units
        for repeat in records.arrears(unit).possible_duplicates
    ]
    assert len(expected) == 265
    assert sorted(found) == sorted(expected.values())


def test_number_of_doubtful_units_is_the_one_in_the_plan(records: Records) -> None:
    doubtful = [
        unit
        for unit in records.units
        if records.arrears(unit).left_out or records.arrears(unit).possible_duplicates
    ]
    assert len(doubtful) == 484


def test_every_old_ticket_is_found_under_its_unit(
    records: Records, files: Path
) -> None:
    expected = {
        (row["building"], row["unit_id"], row["ticket_id"])
        for row in rows(files / "tickets.csv")
    }
    found = {
        (*unit, ticket.ticket_id)
        for unit in records.units
        for ticket in records.old_tickets(unit)
    }
    assert len(expected) == 300
    assert found == expected


def test_possible_duplicate_stays_in_the_balance_and_its_extra_is_shown(
    tmp_path: Path,
) -> None:
    records = small(
        tmp_path,
        ledger=[
            entry("M1", "charge", "2026-01-01", "300.00"),
            entry("M2", "payment", "2026-01-05", "100.00", "MER-D001"),
            entry("M3", "payment", "2026-01-05", "100.00", "MER-D001"),
            entry("M4", "payment", "2026-01-05", "100.00", "MER-D001"),
        ],
    )
    arrears = records.arrears(UNIT)
    assert arrears.balance == 0
    [repeat] = arrears.possible_duplicates
    assert repeat.entry_type == "payment"
    assert repeat.extra == Decimal("200.00")


def test_last_entry_is_the_latest_date_not_the_last_row(tmp_path: Path) -> None:
    records = small(
        tmp_path,
        ledger=[
            entry("M1", "charge", "2026-03-01", "1.00"),
            entry("M2", "charge", "2026-01-01", "1.00"),
        ],
    )
    assert str(records.arrears(UNIT).last_entry) == "2026-03-01"


def test_unit_without_entries_has_no_last_entry(tmp_path: Path) -> None:
    arrears = small(tmp_path).arrears(UNIT)
    assert arrears.balance == 0
    assert arrears.last_entry is None


def test_left_out_row_goes_to_the_unit_in_its_own_building(tmp_path: Path) -> None:
    records = small(
        tmp_path, quarantine=["ledger_CEM.csv,C1,missing amount,Blk A 1-1,2026-01-01,"]
    )
    assert records.arrears(UNIT).left_out == []
    [row] = records.arrears(("CEM", "A-01-01")).left_out
    assert (row.row_id, row.reasons) == ("C1", "missing amount")


def test_left_out_row_of_another_file_is_not_a_doubt_on_the_balance(
    tmp_path: Path,
) -> None:
    records = small(tmp_path, quarantine=["tickets.csv,T1,invalid opened_on,A-01-01,,"])
    arrears = records.arrears(UNIT)
    assert (arrears.left_out, arrears.left_out_rows_of_unknown_units) == ([], 0)


def test_unknown_unit_is_refused(records: Records) -> None:
    with pytest.raises(UnknownUnit):
        records.arrears(("MER", "Z-99-99"))


def test_missing_files_say_what_to_run(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="python -m ingest"):
        load(tmp_path)
