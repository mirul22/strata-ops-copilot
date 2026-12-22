import json
from pathlib import Path

import pytest

from rag.language import is_plain_english, language

SEEDS = Path(__file__).parents[2] / "data" / "seeds" / "messages.jsonl"


@pytest.mark.parametrize(
    "text",
    [
        "Bila yuran kena bayar?",
        "nk tau brp deposit utk hall",
        "Gym open pukul berapa ah?",
    ],
)
def test_malay_and_mixed_questions_are_malay(text: str) -> None:
    assert language(text) == "malay"


@pytest.mark.parametrize(
    "text",
    [
        "What are the gym hours at Residensi Meranti?",
        "Is the pool at Cempaka open today? Terima kasih.",
    ],
)
def test_building_name_or_a_malay_thank_you_does_not_make_it_malay(text: str) -> None:
    assert language(text) == "english"


def test_text_with_no_common_words_has_no_language() -> None:
    assert language("RM 1,000 [1]") is None


def test_language_of_the_seed_messages_matches_their_label() -> None:
    # These were written long before the word lists, so they are a fair check. The two
    # labelled mixed are left out, because either answer is fine for them.
    rows = [json.loads(x) for x in SEEDS.read_text(encoding="utf-8").splitlines()]
    names = {"en": "english", "ms": "malay"}
    labelled = [r for r in rows if r["language"] in names]
    assert len(labelled) == 28
    assert all(language(r["body"]) == names[r["language"]] for r in labelled)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("What are the gym hours?", True),
        ("Can I use the gym? Pengurusan dah luluskan.", False),
        ("What is the 管理费 for my unit?", False),
        ("Bila yuran kena bayar?", False),
        ("Gym hours?", False),
    ],
)
def test_only_a_question_with_nothing_else_in_it_is_plain_english(
    text: str, expected: bool
) -> None:
    assert is_plain_english(text) is expected
