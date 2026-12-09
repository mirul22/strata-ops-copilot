import csv
from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_rows(path: Path, model: type[BaseModel], rows: Sequence[BaseModel]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(model.model_fields), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(row.model_dump() for row in rows)
