import datetime as dt
import json
import re
import shutil
from pathlib import Path

import pytest

from ingest.__main__ import main as ingest
from ingest.ledger import ingest_ledger
from ingest.tests.conftest import Run
from ingest.units import normalise_unit_label, parse_date

SHORT_DATE = re.compile(r"\d{2}-[A-Z][a-z]{2}-\d{2}")
INPUT_FILES = (
    "units.csv",
    "residents.csv",
    "ledger_MER.csv",
    "ledger_CEM.csv",
    "ledger_SER.csv",
)


def clean_by_id(run: Run) -> dict[str, dict[str, str]]:
    return {r["row_id"]: r for r in run.out("ledger.csv")}


def quarantine_by_id(run: Run) -> dict[str, dict[str, str]]:
    return {
        r["row_id"]: r
        for r in run.out("quarantine.csv")
        if r["source"].startswith("ledger")
    }


def test_resident_units_match_answer_key(run: Run) -> None:
    key = run.data("answer_key.csv")
    out = run.out("residents.csv")
    assert len(out) == len(key) == 763
    for got, want in zip(out, key, strict=True):
        assert got["resident_id"] == want["resident_id"]
        assert got["unit_id"] == want["unit_id"]


def test_si01_rows_are_normalised_and_kept(run: Run) -> None:
    clean = clean_by_id(run)
    planted = run.planted("SI-01")
    assert planted
    for key in planted:
        assert clean[key["row_id"]]["unit_id"] == key["unit_id"]


def test_si02_copies_are_flagged_not_deleted(run: Run) -> None:
    clean = clean_by_id(run)
    planted = run.planted("SI-02")
    assert planted
    groups = {clean[key["row_id"]]["duplicate_group"] for key in planted}
    assert "" not in groups
    assert len(groups) == len(planted)


def test_si03_rows_quarantined_for_amount(run: Run) -> None:
    quarantined = quarantine_by_id(run)
    planted = run.planted("SI-03")
    assert planted
    for key in planted:
        reasons = quarantined[key["row_id"]]["reasons"]
        assert "missing amount" in reasons or "negative amount" in reasons


def test_si04_rows_quarantined_or_reformatted(run: Run) -> None:
    clean = clean_by_id(run)
    quarantined = quarantine_by_id(run)
    planted = run.planted("SI-04")
    reformatted = 0
    for key in planted:
        row_id = key["row_id"]
        if SHORT_DATE.fullmatch(run.input_date(row_id)):
            reformatted += 1
            assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", clean[row_id]["date"])
        else:
            assert "date" in quarantined[row_id]["reasons"]
    assert 0 < reformatted < len(planted)


def test_si05_rows_quarantined_as_unknown_unit(run: Run) -> None:
    quarantined = quarantine_by_id(run)
    planted = run.planted("SI-05")
    assert planted
    for key in planted:
        assert "unknown unit" in quarantined[key["row_id"]]["reasons"]


def test_no_unplanted_row_is_quarantined(run: Run) -> None:
    allowed = {
        k["row_id"] for issue in ("SI-03", "SI-04", "SI-05") for k in run.planted(issue)
    }
    assert set(quarantine_by_id(run)) <= allowed


def test_no_row_is_lost(run: Run) -> None:
    for source in (
        "units.csv",
        "residents.csv",
        "ledger_MER.csv",
        "ledger_CEM.csv",
        "ledger_SER.csv",
    ):
        received = len(run.data(source))
        quarantined = sum(r["source"] == source for r in run.out("quarantine.csv"))
        if source.startswith("ledger"):
            kept = sum(r["building"] == source[7:10] for r in run.out("ledger.csv"))
        else:
            kept = len(run.out(source))
        assert kept + quarantined == received


def test_report_counts_match_answer_key(run: Run) -> None:
    report = json.loads((run.out_dir / "data_quality.json").read_text(encoding="utf-8"))
    ledgers = [s for s in report["sources"] if s["source"].startswith("ledger")]
    residents = next(s for s in report["sources"] if s["source"] == "residents.csv")
    planted = {
        i: len(run.planted(i)) for i in ("SI-01", "SI-02", "SI-03", "SI-04", "SI-05")
    }
    short = sum(
        bool(SHORT_DATE.fullmatch(run.input_date(k["row_id"])))
        for k in run.planted("SI-04")
    )

    assert sum(s["labels_normalised"] for s in ledgers) == planted["SI-01"]
    assert sum(s["duplicate_groups"] for s in ledgers) == planted["SI-02"]
    assert sum(s["dates_reformatted"] for s in ledgers) == short
    expected_quarantine = planted["SI-03"] + planted["SI-04"] - short + planted["SI-05"]
    assert sum(s["quarantined"] for s in ledgers) == expected_quarantine
    assert len(residents["multi_building_residents"]) == 3


def test_report_contains_no_ic_or_phone(run: Run) -> None:
    identifiers = [r["ic_number"] for r in run.data("residents.csv")]
    identifiers += [r["phone"] for r in run.data("residents.csv")]
    for name in ("data_quality.json", "data_quality.md", "quarantine.csv"):
        text = (run.out_dir / name).read_text(encoding="utf-8")
        assert not any(value in text for value in identifiers)


def test_ingest_never_reads_answer_keys(run: Run, tmp_path: Path) -> None:
    only_inputs = tmp_path / "data"
    only_inputs.mkdir()
    for name in INPUT_FILES:
        shutil.copy(run.data_dir / name, only_inputs / name)
    ingest(only_inputs, tmp_path / "out")
    for name in ("ledger.csv", "quarantine.csv", "residents.csv"):
        assert (tmp_path / "out" / name).read_bytes() == (
            run.out_dir / name
        ).read_bytes()

    sources = Path(__file__).parents[1].glob("*.py")
    assert not any("answer_key" in p.read_text(encoding="utf-8") for p in sources)


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("A-12-03", "A-12-03"),
        ("A-12-3", "A-12-03"),
        ("A12-03", "A-12-03"),
        ("Blk A 12-3", "A-12-03"),
        ("Z-99-9", "Z-99-09"),
        ("A-12", None),
        ("", None),
        ("unit twelve", None),
    ],
)
def test_normalise_unit_label(label: str, expected: str | None) -> None:
    assert normalise_unit_label(label) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-03-12", (dt.date(2026, 3, 12), False)),
        ("12-Mar-26", (dt.date(2026, 3, 12), True)),
        ("31/02/2026", (None, False)),
        ("2026-13-01", (None, False)),
        ("31-Feb-26", (None, False)),
        ("", (None, False)),
    ],
)
def test_parse_date(text: str, expected: tuple[dt.date | None, bool]) -> None:
    assert parse_date(text) == expected


def test_bad_entry_type_is_quarantined(tmp_path: Path) -> None:
    path = tmp_path / "ledger_MER.csv"
    path.write_text(
        "row_id,unit_label,entry_type,period,date,amount\n"
        "MER-00001,A-01-01,refund,2026-01,2026-01-05,280.00\n",
        encoding="utf-8",
    )
    result = ingest_ledger(path, "MER", {("MER", "A-01-01")})
    assert result.clean == []
    assert result.quarantine[0].reasons == "invalid entry_type"
