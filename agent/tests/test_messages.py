from pathlib import Path

import pytest

from agent.messages import UnknownMessage, read_message


def test_message_is_read_with_its_unit_and_resident(messages: Path) -> None:
    message = read_message("M02", messages)
    record = (message.building, message.unit_id, message.resident_id)
    assert record == ("CEM", "B-14-03", "R0558")


def test_unknown_message_is_reported(messages: Path) -> None:
    with pytest.raises(UnknownMessage):
        read_message("M99", messages)


def test_missing_file_says_how_to_make_it(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="python -m ingest"):
        read_message("M02", tmp_path / "messages.jsonl")
