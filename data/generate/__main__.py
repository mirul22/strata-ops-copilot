import random
from pathlib import Path

from data.generate.buildings import BUILDINGS, generate_units
from data.generate.csv_io import write_csv
from data.generate.documents import generate_documents
from data.generate.ledger import LedgerKeyRow, generate_ledger
from data.generate.residents import generate_residents, load_names

SEED = 42
# One generator per seed, so changing one step never shifts another's output.
RESIDENTS_SEED = SEED
LEDGER_SEED = SEED + 1
DOCUMENTS_SEED = SEED + 2
OUT_DIR = Path(__file__).parents[1] / "out"
DOCS_SRC = Path(__file__).parents[1] / "seeds" / "docs"


def main(out_dir: Path = OUT_DIR) -> None:
    units = generate_units(BUILDINGS)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(out_dir / "units.csv", units)
    residents, answer_key = generate_residents(
        units, load_names(), random.Random(RESIDENTS_SEED)
    )
    write_csv(out_dir / "residents.csv", residents)
    write_csv(out_dir / "answer_key.csv", answer_key)
    ledger_rng = random.Random(LEDGER_SEED)
    ledger_key: list[LedgerKeyRow] = []
    for building in BUILDINGS:
        rows, key = generate_ledger(building, units, ledger_rng)
        write_csv(out_dir / f"ledger_{building.code}.csv", rows)
        ledger_key += key
    write_csv(out_dir / "answer_key_ledger.csv", ledger_key)
    doc_key = generate_documents(
        DOCS_SRC, out_dir / "docs", random.Random(DOCUMENTS_SEED)
    )
    write_csv(out_dir / "answer_key_docs.csv", doc_key)


if __name__ == "__main__":
    main()
