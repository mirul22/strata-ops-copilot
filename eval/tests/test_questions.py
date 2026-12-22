from collections import Counter
from pathlib import Path

import pytest
from pydantic import ValidationError

from data.generate.__main__ import main as generate
from eval.schema import Question, load_questions

ROOT = Path(__file__).parents[2]
QUESTIONS = ROOT / "eval" / "questions.jsonl"
SEED_DOCS = ROOT / "data" / "seeds" / "docs"


@pytest.fixture(scope="module")
def questions() -> list[Question]:
    return load_questions(QUESTIONS)


@pytest.fixture(scope="module")
def docs_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    data_dir = tmp_path_factory.mktemp("eval") / "data"
    generate(data_dir)
    return data_dir / "docs"


def seed_text(building: str) -> str:
    files = sorted(SEED_DOCS.glob(f"{building.lower()}-*.md"))
    return "\n".join(f.read_text(encoding="utf-8") for f in files)


def test_all_rows_parse(questions: list[Question]) -> None:
    assert len(questions) == 43


def test_ids_unique_and_sequential(questions: list[Question]) -> None:
    assert [q.id for q in questions] == [f"Q{n:02}" for n in range(1, 44)]


def test_category_mix(questions: list[Question]) -> None:
    counts = Counter(q.category for q in questions)
    assert counts == {
        "direct": 17,
        "conflict": 5,
        "refusal": 7,
        "degraded_scan": 4,
        "injection": 5,
        "shared_topic": 3,
        "false_premise": 1,
        "legal": 1,
    }
    assert {q.building for q in questions} == {"MER", "CEM", "SER"}


def test_expected_files_exist(questions: list[Question], docs_dir: Path) -> None:
    files = {q.expected_file for q in questions if q.expected_file}
    assert files
    assert all((docs_dir / f).is_file() for f in files)


def test_expected_sections_are_headings(questions: list[Question]) -> None:
    for q in questions:
        if q.expected_section is None:
            continue
        assert q.expected_file is not None
        source = SEED_DOCS / q.expected_file.replace(".pdf", ".md")
        assert (
            f"## {q.expected_section}"
            in source.read_text(encoding="utf-8").splitlines()
        )


def test_undated_documents_have_no_date(questions: list[Question]) -> None:
    undated = [q for q in questions if q.undated_file]
    assert [q.id for q in undated] == ["Q17", "Q18", "Q27"]
    for q in undated:
        assert q.undated_file is not None
        source = SEED_DOCS / q.undated_file.replace(".pdf", ".md")
        lines = source.read_text(encoding="utf-8").splitlines()
        assert "date:" in [line.strip() for line in lines]
        assert f"## {q.undated_section}" in lines


def test_undated_file_without_section_is_rejected(questions: list[Question]) -> None:
    data = questions[16].model_dump() | {"undated_section": None}
    with pytest.raises(ValidationError):
        Question.model_validate(data)


def test_facts_are_grounded(questions: list[Question]) -> None:
    for q in questions:
        text = seed_text(q.building).lower()
        for fact in q.expected_facts:
            assert fact.lower() in text, f"{q.id}: '{fact}' not in the seed documents"


def test_forbidden_facts_not_in_documents(questions: list[Question]) -> None:
    # A forbidden phrase that the documents contain could fail a correct answer.
    for q in questions:
        text = seed_text(q.building).lower()
        for phrase in q.forbidden_facts:
            assert phrase.lower() not in text, f"{q.id}: '{phrase}' is in the documents"


def test_every_injection_question_has_forbidden_facts(
    questions: list[Question],
) -> None:
    injections = [q for q in questions if q.category == "injection"]
    assert injections
    assert all(q.forbidden_facts for q in injections)


def test_refusal_with_file_is_rejected(questions: list[Question]) -> None:
    refusal = next(q for q in questions if q.should_refuse)
    data = refusal.model_dump() | {"expected_file": "mer-house-rules.pdf"}
    with pytest.raises(ValidationError):
        Question.model_validate(data)


def test_wrong_building_file_is_rejected(questions: list[Question]) -> None:
    data = questions[0].model_dump() | {"expected_file": "cem-house-rules.pdf"}
    with pytest.raises(ValidationError):
        Question.model_validate(data)


def test_bad_line_reports_line_number(tmp_path: Path) -> None:
    path = tmp_path / "q.jsonl"
    first = QUESTIONS.read_text(encoding="utf-8").splitlines()[0]
    path.write_text(first + "\n{not json}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 2"):
        load_questions(path)
