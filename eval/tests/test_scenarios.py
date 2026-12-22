from pathlib import Path

import pytest
from pydantic import ValidationError

from eval.run_agent import SCENARIOS
from eval.scenarios import Scenario, load_scenarios
from rag.redact import redact

FAULT = {
    "id": "S01",
    "kind": "fault",
    "language": "english",
    "building": "MER",
    "unit_id": "A-01-01",
    "body": "The lift is stuck",
    "expected": "ticket",
    "category": "lift",
}


@pytest.fixture(scope="module")
def scenarios() -> list[Scenario]:
    return load_scenarios(SCENARIOS)


def test_ids_are_unique(scenarios: list[Scenario]) -> None:
    assert len({s.id for s in scenarios}) == len(scenarios)


def test_every_language_has_faults_and_other_messages(
    scenarios: list[Scenario],
) -> None:
    for language in ("english", "malay", "short_form", "manglish"):
        group = {s.expected for s in scenarios if s.language == language}
        assert group == {"ticket", "no_ticket", "refuse"}, language


def test_every_category_has_a_fault(scenarios: list[Scenario]) -> None:
    assert len({s.category for s in scenarios if s.category}) == 8


def test_no_ic_or_phone_number_in_the_messages(scenarios: list[Scenario]) -> None:
    assert [s.id for s in scenarios if redact(s.body) != s.body] == []


@pytest.mark.parametrize(
    "change",
    [
        {"expected": "refuse", "category": None},
        {"expected": "no_ticket", "category": None},
        {"category": None},
        {"kind": "waiver"},
        {"kind": "no_fault", "expected": "no_ticket"},
        {"extra": 1},
    ],
)
def test_fields_that_disagree_are_rejected(change: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Scenario.model_validate(FAULT | change)


def test_bad_line_is_named(tmp_path: Path) -> None:
    path = tmp_path / "scenarios.jsonl"
    path.write_text('{"id": "S01"}\n')
    with pytest.raises(ValueError, match="line 1"):
        load_scenarios(path)
