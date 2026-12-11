import random
from datetime import date
from pathlib import Path

import pytest

from data.generate.__main__ import CONTRACTORS_SEED, TICKETS_SEED
from data.generate.__main__ import main as generate
from data.generate.buildings import BUILDINGS, Unit
from data.generate.contractors import (
    Contractor,
    ContractorKeyRow,
    generate_contractors,
    load_contractor_seeds,
)
from data.generate.ledger import LEDGER_END
from data.generate.residents import AnswerKeyRow, Names
from data.generate.tickets import (
    CATEGORIES,
    Summaries,
    Ticket,
    TicketKeyRow,
    generate_tickets,
    load_summaries,
)

Result = tuple[list[Ticket], list[TicketKeyRow]]


@pytest.fixture
def contractor_result(names: Names) -> tuple[list[Contractor], list[ContractorKeyRow]]:
    seeds = load_contractor_seeds()
    return generate_contractors(seeds, names, random.Random(CONTRACTORS_SEED))


def planted_ids(key: list[ContractorKeyRow]) -> set[str]:
    return {k.contractor_id for k in key if k.issue_id in ("SI-14", "SI-15")}


def build(
    units: list[Unit],
    answer_key: list[AnswerKeyRow],
    contractor_result: tuple[list[Contractor], list[ContractorKeyRow]],
    summaries: Summaries,
) -> Result:
    contractors, key = contractor_result
    return generate_tickets(
        units,
        answer_key,
        contractors,
        planted_ids(key),
        summaries,
        random.Random(TICKETS_SEED),
    )


@pytest.fixture
def tickets(
    units: list[Unit],
    answer_key: list[AnswerKeyRow],
    contractor_result: tuple[list[Contractor], list[ContractorKeyRow]],
) -> Result:
    return build(units, answer_key, contractor_result, load_summaries())


def test_same_seed_gives_same_rows(
    units: list[Unit],
    answer_key: list[AnswerKeyRow],
    contractor_result: tuple[list[Contractor], list[ContractorKeyRow]],
    tickets: Result,
) -> None:
    again = build(units, answer_key, contractor_result, load_summaries())
    assert again == tickets


def test_main_output_is_byte_identical(tmp_path: Path) -> None:
    generate(tmp_path / "a")
    generate(tmp_path / "b")
    for name in ("tickets.csv", "answer_key_tickets.csv"):
        assert (tmp_path / "a" / name).read_bytes() == (
            tmp_path / "b" / name
        ).read_bytes()


def test_schema(tickets: Result, units: list[Unit]) -> None:
    rows, _ = tickets
    assert len(rows) == len(units) // 2
    assert [t.ticket_id for t in rows] == [f"T{n:04}" for n in range(1, len(rows) + 1)]
    codes = {b.code for b in BUILDINGS}
    for t in rows:
        assert t.building in codes
        assert t.category in CATEGORIES
        assert t.priority in ("low", "medium", "high")
        assert t.status in ("open", "in_progress", "closed")
        opened = date.fromisoformat(t.opened_on)
        assert opened <= LEDGER_END
        assert (t.status == "closed") == bool(t.closed_on)
        if t.closed_on:
            assert opened <= date.fromisoformat(t.closed_on) <= LEDGER_END


def test_si05_tickets_are_exactly_the_unknown_units(
    tickets: Result, units: list[Unit]
) -> None:
    rows, key = tickets
    known = {(u.building, u.unit_id) for u in units}
    unknown = {t.ticket_id for t in rows if (t.building, t.unit_label) not in known}
    assert unknown == {k.ticket_id for k in key}
    assert unknown
    assert all(t.resident_id == "" for t in rows if t.ticket_id in unknown)


def test_reporters_live_in_the_ticket_unit(
    tickets: Result, answer_key: list[AnswerKeyRow]
) -> None:
    rows, key = tickets
    planted = {k.ticket_id for k in key}
    lives_in = {(r.resident_id, r.building, r.unit_id) for r in answer_key}
    for t in rows:
        if t.ticket_id not in planted:
            assert (t.resident_id, t.building, t.unit_label) in lives_in


def test_contractors_match_trade_and_building_and_are_not_planted(
    tickets: Result,
    contractor_result: tuple[list[Contractor], list[ContractorKeyRow]],
) -> None:
    rows, _ = tickets
    contractors, key = contractor_result
    by_id = {c.contractor_id: c for c in contractors}
    planted = planted_ids(key)
    assigned = [t for t in rows if t.contractor_id]
    assert assigned
    for t in assigned:
        contractor = by_id[t.contractor_id]
        assert t.contractor_id not in planted
        assert contractor.trade == t.category
        assert t.building in contractor.buildings.split(";")
    assert all(not t.contractor_id for t in rows if t.category in ("noise", "parking"))


def test_summary_seed_with_unknown_category_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "summaries.csv"
    path.write_text("category,summary\nfireworks,Loud bang\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown category"):
        load_summaries(path)
