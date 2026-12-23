import pytest

from rag.redact import redact, redact_counted


@pytest.mark.parametrize(
    "text",
    [
        "IC 850214-10-5523 here",
        "IC 850214105523 here",
        "IC 900101 14 5678 here",
    ],
)
def test_redact_ic_formats(text: str) -> None:
    assert redact(text) == "IC [IC] here"


@pytest.mark.parametrize(
    "phone",
    [
        "012-345 6789",
        "012-3456789",
        "0123456789",
        "011-2345 6789",
        "+6012-345 6789",
        "+60123456789",
        "03-2345 6789",
        "04-234 5678",
        "+60 12-345 6789",
        "60 12 345 6789",
        "+60 3-1234 5678",
        "+601112345678",
        "082-123 456",
        "01-2345 6789",
    ],
)
def test_redact_phone_formats(phone: str) -> None:
    assert redact(f"call {phone} now") == "call [PHONE] now"


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        ("A-12-03+900101145678", "A-12-03+[IC]"),
        ("A-12-03+601112345678", "A-12-03+[PHONE]"),
        ("card 123456 900101-14-5678", "card 123456 [IC]"),
        ("bay 085 012-345 6789", "bay 085 [PHONE]"),
    ],
)
def test_redact_masks_whole_number_next_to_another(text: str, masked: str) -> None:
    assert redact(text) == masked


def test_redact_leaves_rule_text_alone() -> None:
    text = "Pool open 7.00 am to 10.00 pm. Deposit RM 1,000. Dated 2025-06-14."
    assert redact(text) == text


def test_redact_counted_reports_each_kind() -> None:
    text = "IC 850214-10-5523, call 012-345 6789 or +60123456789"
    assert redact_counted(text) == ("IC [IC], call [PHONE] or [PHONE]", 1, 2)
