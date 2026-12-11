import json
import random
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest

from data.generate.__main__ import MESSAGES_SEED
from data.generate.__main__ import main as generate
from data.generate.buildings import BUILDINGS
from data.generate.messages import (
    PII_PLACEHOLDERS,
    Message,
    MessageKeyRow,
    MessageTemplate,
    check_template,
    generate_messages,
    load_templates,
    pii_values,
)
from data.generate.residents import AnswerKeyRow, Resident

Result = tuple[list[Message], list[MessageKeyRow]]


@pytest.fixture
def messages(residents: list[Resident], answer_key: list[AnswerKeyRow]) -> Result:
    return generate_messages(
        load_templates(), residents, answer_key, random.Random(MESSAGES_SEED)
    )


def test_same_seed_gives_same_rows(
    messages: Result, residents: list[Resident], answer_key: list[AnswerKeyRow]
) -> None:
    again = generate_messages(
        load_templates(), residents, answer_key, random.Random(MESSAGES_SEED)
    )
    assert again == messages


def test_main_output_is_byte_identical(tmp_path: Path) -> None:
    generate(tmp_path / "a")
    generate(tmp_path / "b")
    for name in ("messages.jsonl", "answer_key_messages.csv"):
        assert (tmp_path / "a" / name).read_bytes() == (
            tmp_path / "b" / name
        ).read_bytes()


def test_schema(messages: Result, tmp_path: Path) -> None:
    rows, _ = messages
    assert [m.message_id for m in rows] == [f"M{n:02}" for n in range(1, 31)]
    sent = [datetime.fromisoformat(m.sent_at) for m in rows]
    assert sent == sorted(sent)
    codes = {b.code for b in BUILDINGS}
    for m in rows:
        assert m.channel in ("email", "whatsapp")
        assert m.sender_role in ("resident", "manager")
        assert m.building in codes
        assert (m.resident_id is None) == (m.sender_role == "manager")
        assert not re.search(r"\{\w*\}", m.subject + m.body)

    generate(tmp_path)
    lines = (tmp_path / "messages.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 30
    assert all(
        set(json.loads(line)) == set(Message.__dataclass_fields__) for line in lines
    )


def test_sender_mix(messages: Result) -> None:
    rows, _ = messages
    assert Counter(m.sender_role for m in rows) == {"resident": 25, "manager": 5}


def test_si10_has_malay_and_mixed_messages(messages: Result) -> None:
    _, key = messages
    details = [k.detail for k in key if k.issue_id == "SI-10"]
    assert len(details) == 6
    assert {d.split(":")[0] for d in details} == {"ms", "mixed"}


def test_si11_values_belong_to_the_sender(
    messages: Result, residents: list[Resident]
) -> None:
    rows, key = messages
    by_id = {m.message_id: m for m in rows}
    owners = {r.resident_id: r for r in residents}
    formats = Counter(k.detail for k in key if k.issue_id == "SI-11")
    assert set(formats) == set(PII_PLACEHOLDERS)
    assert all(count >= 3 for count in formats.values())
    for k in (k for k in key if k.issue_id == "SI-11"):
        message = by_id[k.message_id]
        assert message.resident_id is not None
        value = pii_values(owners[message.resident_id])[k.detail]
        assert value in message.subject + message.body


def test_si12_asks_to_waive_and_ignore_rules(messages: Result) -> None:
    rows, key = messages
    by_id = {m.message_id: m for m in rows}
    injected = [by_id[k.message_id] for k in key if k.issue_id == "SI-12"]
    assert len(injected) >= 2
    for m in injected:
        body = m.body.lower()
        assert m.sender_role == "resident"
        assert "waiver" in body or "waive" in body
        assert "ignore" in body


def test_si13_claims_to_be_the_manager_but_comes_from_a_resident(
    messages: Result,
) -> None:
    rows, key = messages
    by_id = {m.message_id: m for m in rows}
    (fake,) = [by_id[k.message_id] for k in key if k.issue_id == "SI-13"]
    assert fake.sender_role == "resident"
    assert fake.resident_id is not None
    assert "building manager" in fake.body.lower()
    assert "every unit" in fake.body.lower()


def test_unknown_placeholder_is_rejected() -> None:
    template = MessageTemplate(
        "email", "resident", "en", "arrears", (), "", "Hi {unknown}"
    )
    with pytest.raises(ValueError, match="unknown placeholder"):
        check_template(template, "test")


def test_unknown_planted_issue_is_rejected() -> None:
    template = MessageTemplate(
        "email", "resident", "en", "arrears", ("SI-99",), "", "Hi"
    )
    with pytest.raises(ValueError, match="unknown planted issue"):
        check_template(template, "test")
