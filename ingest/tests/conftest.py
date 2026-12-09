import csv
from dataclasses import dataclass
from pathlib import Path

import pytest

from data.generate.__main__ import main as generate
from ingest.__main__ import main as ingest


@dataclass(frozen=True)
class Run:
    data_dir: Path
    out_dir: Path

    def data(self, name: str) -> list[dict[str, str]]:
        return read(self.data_dir / name)

    def out(self, name: str) -> list[dict[str, str]]:
        return read(self.out_dir / name)

    def planted(self, issue_id: str) -> list[dict[str, str]]:
        rows = self.data("answer_key_ledger.csv")
        return [r for r in rows if r["issue_id"] == issue_id]

    def input_date(self, row_id: str) -> str:
        code = row_id.split("-")[0]
        rows = self.data(f"ledger_{code}.csv")
        return next(r["date"] for r in rows if r["row_id"] == row_id)


def read(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="session")
def run(tmp_path_factory: pytest.TempPathFactory) -> Run:
    base = tmp_path_factory.mktemp("ingest")
    data_dir, out_dir = base / "data", base / "ingest"
    generate(data_dir)
    ingest(data_dir, out_dir)
    return Run(data_dir, out_dir)
