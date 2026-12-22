from collections.abc import Iterator
from pathlib import Path

from ingest.__main__ import OUT_DIR
from ingest.models import MessageEntry

MESSAGES_JSONL = OUT_DIR / "messages.jsonl"


class UnknownMessage(Exception):
    pass


def read_messages(path: Path) -> Iterator[MessageEntry]:
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing. Run python -m ingest first.")
    for line in path.read_text(encoding="utf-8").splitlines():
        yield MessageEntry.model_validate_json(line)


def read_message(message_id: str, path: Path = MESSAGES_JSONL) -> MessageEntry:
    for message in read_messages(path):
        if message.message_id == message_id:
            return message
    raise UnknownMessage(message_id)
