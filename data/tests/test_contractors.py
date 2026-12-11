import random
import re
from datetime import date
from pathlib import Path

import pytest

from data.generate.__main__ import CONTRACTORS_SEED
from data.generate.__main__ import main as generate
from data.generate.buildings import BUILDINGS
from data.generate.contractors import (
    TRADES,
    Contractor,
    ContractorKeyRow,
    generate_contractors,
    load_contractor_seeds,
)
from data.generate.ledger import LEDGER_END
from data.generate.residents import Names

Result = tuple[list[Contractor], list[ContractorKeyRow]]
PHONE = re.compile(r"(\+601\d{8,9}|01\d-\d{3} \d{4})")


@pytest.fixture
def contractors(names: Names) -> Result:
    seeds = load_contractor_seeds()
    return generate_contractors(seeds, names, random.Random(CONTRACTORS_SEED))


def key_ids(key: list[ContractorKeyRow], issue: str, detail: str) -> list[str]:
    return [k.contractor_id for k in key if k.issue_id == issue and k.detail == detail]


def test_same_seed_gives_same_rows(names: Names) -> None:
    seeds = load_contractor_seeds()
    first = generate_contractors(seeds, names, random.Random(CONTRACTORS_SEED))
    second = generate_contractors(seeds, names, random.Random(CONTRACTORS_SEED))
    assert first == second


def test_main_output_is_byte_identical(tmp_path: Path) -> None:
    generate(tmp_path / "a")
    generate(tmp_path / "b")
    for name in ("contractors.csv", "answer_key_contractors.csv"):
        assert (tmp_path / "a" / name).read_bytes() == (
            tmp_path / "b" / name
        ).read_bytes()


def test_schema(contractors: Result) -> None:
    rows, _ = contractors
    assert len(rows) == 19
    assert [r.contractor_id for r in rows] == [f"C{n:03}" for n in range(1, 20)]
    codes = {b.code for b in BUILDINGS}
    for r in rows:
        assert r.trade in (*TRADES, "")
        assert r.email.endswith(".example")
        assert set(r.buildings.split(";")) <= codes
        assert r.phone == "" or PHONE.fullmatch(r.phone)
        date.fromisoformat(r.licence_expiry)
        date.fromisoformat(r.insurance_expiry)


def test_seed_with_unknown_trade_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "contractors.csv"
    path.write_text("name,trade\nAcme Works,welding\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown trade"):
        load_contractor_seeds(path)


def test_si14_expiry_dates_are_in_the_past(contractors: Result) -> None:
    rows, key = contractors
    by_id = {r.contractor_id: r for r in rows}
    (licence,) = key_ids(key, "SI-14", "licence_expired")
    (insurance,) = key_ids(key, "SI-14", "insurance_expired")
    assert date.fromisoformat(by_id[licence].licence_expiry) < LEDGER_END
    assert date.fromisoformat(by_id[insurance].insurance_expiry) < LEDGER_END
    expired = {licence, insurance}
    for r in rows:
        if r.contractor_id not in expired:
            assert date.fromisoformat(r.licence_expiry) > LEDGER_END
            assert date.fromisoformat(r.insurance_expiry) > LEDGER_END


def test_si15_missing_fields_and_duplicate(contractors: Result) -> None:
    rows, key = contractors
    by_id = {r.contractor_id: r for r in rows}
    (no_trade,) = key_ids(key, "SI-15", "missing_trade")
    (no_phone,) = key_ids(key, "SI-15", "missing_phone")
    assert by_id[no_trade].trade == ""
    assert by_id[no_phone].phone == ""
    (copy,) = [k for k in key if k.detail.startswith("duplicate_of:")]
    original = by_id[copy.detail.removeprefix("duplicate_of:")]
    duplicate = by_id[copy.contractor_id]
    assert duplicate.phone == original.phone
    assert duplicate.name != original.name
    assert duplicate.name.lower().replace(".", "") == original.name.lower().replace(
        ".", ""
    )


def test_every_trade_covers_every_building_without_planted_rows(
    contractors: Result,
) -> None:
    rows, key = contractors
    planted = {k.contractor_id for k in key if k.issue_id in ("SI-14", "SI-15")}
    for trade in TRADES:
        covered: set[str] = set()
        for r in rows:
            if r.trade == trade and r.contractor_id not in planted:
                covered |= set(r.buildings.split(";"))
        assert covered == {b.code for b in BUILDINGS}


def test_si11_key_lists_both_phone_formats(contractors: Result) -> None:
    rows, key = contractors
    formats = {k.detail for k in key if k.issue_id == "SI-11"}
    assert formats == {"phone_dashed", "phone_intl"}
    assert len([k for k in key if k.issue_id == "SI-11"]) == sum(
        1 for r in rows if r.phone
    )
