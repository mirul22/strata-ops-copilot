import csv
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from data.generate.buildings import Unit
from data.generate.ledger import LedgerKeyRow, LedgerRow
from data.generate.residents import AnswerKeyRow, Resident


def write_csv(
    path: Path,
    rows: Sequence[Unit | Resident | AnswerKeyRow | LedgerRow | LedgerKeyRow],
) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(
            f, fieldnames=list(asdict(rows[0])), lineterminator="\n"
        )
        writer.writeheader()
        writer.writerows(asdict(row) for row in rows)
