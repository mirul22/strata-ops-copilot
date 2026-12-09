import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import pytest

from data.generate.__main__ import main
from data.generate.buildings import BUILDINGS, Building, Unit
from data.generate.residents import (
    REQUIRED_PARTS,
    AnswerKeyRow,
    Names,
    Resident,
    load_names,
)

CANONICAL = re.compile(r"[A-Z]-\d{2}-\d{2}")
VARIANTS = (
    re.compile(r"[A-Z]-\d{1,2}-\d"),
    re.compile(r"[A-Z]\d{1,2}-\d{2}"),
    re.compile(r"Blk [A-Z] \d{1,2}-\d"),
)


def test_generate_units_counts_match_discovery(units: list[Unit]) -> None:
    counts = Counter(u.building for u in units)
    assert counts == {"MER": 320, "CEM": 210, "SER": 90}
    assert len(units) == 620


def test_generate_units_ids_are_canonical_and_unique(units: list[Unit]) -> None:
    assert all(CANONICAL.fullmatch(u.unit_id) for u in units)
    assert len({(u.building, u.unit_id) for u in units}) == len(units)


def test_residents_every_unit_has_one_owner(residents: list[Resident]) -> None:
    owners = Counter(r.building for r in residents if r.role == "owner")
    assert owners == {"MER": 320, "CEM": 210, "SER": 90}


def test_unit_labels_include_all_si01_variants(residents: list[Resident]) -> None:
    labels = [r.unit_label for r in residents]
    assert any(CANONICAL.fullmatch(label) for label in labels)
    for variant in VARIANTS:
        assert any(variant.fullmatch(label) for label in labels)
    canonical = sum(1 for label in labels if CANONICAL.fullmatch(label))
    assert 0.10 <= 1 - canonical / len(labels) <= 0.20


def test_si06_residents_span_two_buildings(residents: list[Resident]) -> None:
    buildings: defaultdict[str, set[str]] = defaultdict(set)
    for r in residents:
        buildings[r.resident_id].add(r.building)
    multi_building = [rid for rid, b in buildings.items() if len(b) > 1]
    assert len(multi_building) == 3


def test_load_names_has_every_group_and_part(names: Names) -> None:
    for group, parts in REQUIRED_PARTS.items():
        for part in parts:
            assert names[group][part]


def test_resident_names_follow_group_patterns(
    residents: list[Resident], names: Names
) -> None:
    seen = set()
    for r in residents:
        if " binti " in r.name:
            given, father = r.name.split(" binti ")
            assert given in names["malay"]["female"]
            assert father in names["malay"]["male"]
            seen.add("malay")
        elif " bin " in r.name:
            given, father = r.name.split(" bin ")
            assert given in names["malay"]["male"]
            assert father in names["malay"]["male"]
            seen.add("malay")
        elif " a/p " in r.name:
            given, father = r.name.split(" a/p ")
            assert given in names["indian"]["female"]
            assert father in names["indian"]["male"]
            seen.add("indian")
        elif " a/l " in r.name:
            given, father = r.name.split(" a/l ")
            assert given in names["indian"]["male"]
            assert father in names["indian"]["male"]
            seen.add("indian")
        else:
            family, given = r.name.split(" ", 1)
            assert family in names["chinese"]["family"]
            assert given in names["chinese"]["male"] + names["chinese"]["female"]
            seen.add("chinese")
    assert seen == {"malay", "chinese", "indian"}


def test_load_names_empty_pool_raises(tmp_path: Path) -> None:
    path = tmp_path / "names.csv"
    path.write_text("group,part,value\nmalay,male,Ahmad\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no malay female"):
        load_names(path)


def test_answer_key_matches_residents_row_for_row(
    residents: list[Resident], answer_key: list[AnswerKeyRow]
) -> None:
    assert len(answer_key) == len(residents)
    for resident, key in zip(residents, answer_key, strict=True):
        assert (key.resident_id, key.building, key.unit_label) == (
            resident.resident_id,
            resident.building,
            resident.unit_label,
        )


def test_answer_key_unit_ids_exist(
    units: list[Unit], answer_key: list[AnswerKeyRow]
) -> None:
    known = {(u.building, u.unit_id) for u in units}
    assert all((k.building, k.unit_id) in known for k in answer_key)


def test_answer_key_label_matches_unit(answer_key: list[AnswerKeyRow]) -> None:
    for key in answer_key:
        block, floor, number = re.findall(r"[A-Z](?![a-z])|\d+", key.unit_label)
        assert key.unit_id == f"{block}-{int(floor):02}-{int(number):02}"


def test_resident_ids_have_no_gaps(residents: list[Resident]) -> None:
    ids = {int(r.resident_id[1:]) for r in residents}
    assert ids == set(range(1, len(ids) + 1))


def test_same_seed_gives_identical_csv(tmp_path: Path) -> None:
    main(tmp_path / "a")
    main(tmp_path / "b")
    names = [
        "units.csv",
        "residents.csv",
        "answer_key.csv",
        "answer_key_ledger.csv",
        "answer_key_docs.csv",
        *(f"ledger_{b.code}.csv" for b in BUILDINGS),
        *(f"docs/{p.name}" for p in sorted((tmp_path / "a" / "docs").glob("*.pdf"))),
    ]
    for name in names:
        assert (tmp_path / "a" / name).read_bytes() == (
            tmp_path / "b" / name
        ).read_bytes()


def test_building_layout_mismatch_raises() -> None:
    with pytest.raises(ValueError, match="expected 100"):
        Building("TST", "Residensi Ujian", ("A",), 10, 9, 100, Decimal("100.00"))
