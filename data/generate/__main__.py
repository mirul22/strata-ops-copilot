import random
from pathlib import Path

from data.generate.buildings import BUILDINGS, generate_units
from data.generate.csv_io import write_csv
from data.generate.ledger import LedgerKeyRow, generate_ledger
from data.generate.residents import generate_residents, load_names

SEED = 42
OUT_DIR = Path(__file__).parents[1] / "out"


def main(out_dir: Path = OUT_DIR) -> None:
    rng = random.Random(SEED)
    units = generate_units(BUILDINGS)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_csv(out_dir / "units.csv", units)
    residents, answer_key = generate_residents(units, load_names(), rng)
    write_csv(out_dir / "residents.csv", residents)
    write_csv(out_dir / "answer_key.csv", answer_key)
    ledger_key: list[LedgerKeyRow] = []
    for building in BUILDINGS:
        rows, key = generate_ledger(building, units, rng)
        write_csv(out_dir / f"ledger_{building.code}.csv", rows)
        ledger_key += key
    write_csv(out_dir / "answer_key_ledger.csv", ledger_key)


if __name__ == "__main__":
    main()
