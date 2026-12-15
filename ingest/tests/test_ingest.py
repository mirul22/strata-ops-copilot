import datetime as dt
import json
import re
import shutil
from pathlib import Path

import pytest

from ingest.__main__ import main as ingest
from ingest.contractors import name_key
from ingest.ledger import ingest_ledger
from ingest.messages import check_row as check_message
from ingest.tests.conftest import Run
from ingest.tickets import ingest_tickets
from ingest.units import normalise_unit_label, parse_date
from rag.redact import IC, PHONE

SHORT_DATE = re.compile(r"\d{2}-[A-Z][a-z]{2}-\d{2}")
INPUT_FILES = (
    "units.csv",
    "residents.csv",
    "ledger_MER.csv",
    "ledger_CEM.csv",
    "ledger_SER.csv",
    "contractors.csv",
    "tickets.csv",
    "messages.jsonl",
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
    for source in INPUT_FILES:
        if source.endswith(".jsonl"):
            continue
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
    for name in (
        "ledger.csv",
        "quarantine.csv",
        "residents.csv",
        "contractors.csv",
        "tickets.csv",
        "messages.jsonl",
    ):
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


def contractor_key(run: Run, issue_id: str) -> dict[str, str]:
    rows = run.data("answer_key_contractors.csv")
    return {r["contractor_id"]: r["detail"] for r in rows if r["issue_id"] == issue_id}


def test_si14_expired_contractors_flagged_not_removed(run: Run) -> None:
    clean = {r["contractor_id"]: r for r in run.out("contractors.csv")}
    planted = contractor_key(run, "SI-14")
    assert planted
    for contractor_id, detail in planted.items():
        assert detail.replace("_", " ") in clean[contractor_id]["flags"]
    flagged = {cid for cid, r in clean.items() if r["flags"]}
    assert flagged == set(planted)


def test_si15_missing_fields_quarantined_and_duplicate_flagged(run: Run) -> None:
    clean = {r["contractor_id"]: r for r in run.out("contractors.csv")}
    quarantined = {
        r["row_id"]: r["reasons"]
        for r in run.out("quarantine.csv")
        if r["source"] == "contractors.csv"
    }
    planted = contractor_key(run, "SI-15")
    for contractor_id, detail in planted.items():
        if detail.startswith("duplicate_of:"):
            assert clean[contractor_id]["duplicate_of"] == detail.split(":")[1]
        else:
            assert quarantined[contractor_id] == detail.replace("_", " ")
    assert len(quarantined) == 2
    assert sum(bool(r["duplicate_of"]) for r in clean.values()) == 1


def test_si05_tickets_for_unknown_units_quarantined(run: Run) -> None:
    quarantined = {
        r["row_id"]: r["reasons"]
        for r in run.out("quarantine.csv")
        if r["source"] == "tickets.csv"
    }
    planted = {r["ticket_id"] for r in run.data("answer_key_tickets.csv")}
    assert len(planted) == 10
    assert quarantined == {ticket_id: "unknown unit" for ticket_id in planted}


def test_ticket_with_unknown_contractor_is_quarantined(tmp_path: Path) -> None:
    path = tmp_path / "tickets.csv"
    path.write_text(
        "ticket_id,building,unit_label,resident_id,category,summary,priority,"
        "status,opened_on,closed_on,contractor_id\n"
        "T0001,MER,A-01-01,R0001,lift,Stuck,high,closed,2026-01-03,2026-01-05,C099\n",
        encoding="utf-8",
    )
    result = ingest_tickets(path, {("MER", "A-01-01")}, {"C001"})
    assert result.clean == []
    assert result.quarantine[0].reasons == "unknown contractor"


def test_contractor_name_key_ignores_case_and_suffix() -> None:
    assert name_key("PAIP CEKAP PLUMBING SDN. BHD.") == name_key(
        "Paip Cekap Plumbing Sdn Bhd"
    )


def messages(path: Path) -> list[dict[str, object]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def test_si11_every_planted_number_is_masked(run: Run) -> None:
    raw = {m["message_id"]: m for m in messages(run.data_dir / "messages.jsonl")}
    out = {m["message_id"]: m for m in messages(run.out_dir / "messages.jsonl")}
    planted = [
        r for r in run.data("answer_key_messages.csv") if r["issue_id"] == "SI-11"
    ]
    assert len(planted) == 12
    for key in planted:
        marker = "[IC]" if key["detail"].startswith("ic") else "[PHONE]"
        assert marker in str(out[key["message_id"]]["body"])
    assert len(out) == len(raw)


def test_si11_report_counts_match_answer_key(run: Run) -> None:
    report = json.loads((run.out_dir / "data_quality.json").read_text(encoding="utf-8"))
    stats = next(s for s in report["sources"] if s["source"] == "messages.jsonl")
    details = [
        r["detail"]
        for r in run.data("answer_key_messages.csv")
        if r["issue_id"] == "SI-11"
    ]
    assert stats["ic_redacted"] == sum(d.startswith("ic") for d in details)
    assert stats["phones_redacted"] == sum(d.startswith("phone") for d in details)


def test_no_raw_ic_or_phone_in_any_output(run: Run) -> None:
    found = [
        match
        for m in messages(run.data_dir / "messages.jsonl")
        for match in IC.findall(str(m["body"])) + PHONE.findall(str(m["body"]))
    ]
    assert found
    for path in run.out_dir.iterdir():
        # The resident register and contractor list hold these numbers by
        # design. Every file built from free text must not.
        if path.name in {"residents.csv", "contractors.csv"}:
            continue
        text = path.read_text(encoding="utf-8")
        assert not any(value in text for value in found), path.name


def test_message_from_resident_of_another_unit_is_quarantined() -> None:
    row: dict[str, object] = {
        "message_id": "M99",
        "channel": "email",
        "sent_at": "2026-10-01T09:00:00",
        "sender_role": "resident",
        "resident_id": "R0001",
        "building": "MER",
        "unit_id": "A-01-02",
        "subject": "",
        "body": "IC 850214-10-5523",
    }
    known = {("MER", "A-01-01"), ("MER", "A-01-02")}
    entry, reasons = check_message(row, known, {("R0001", "MER", "A-01-01")})
    assert entry is None
    assert reasons == ["resident not linked to unit"]
