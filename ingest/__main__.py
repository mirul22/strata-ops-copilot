from pathlib import Path

from ingest.csv_io import write_rows
from ingest.ledger import ingest_ledger
from ingest.models import LedgerEntry, QuarantineRow, ResidentEntry, UnitRow
from ingest.report import write_report
from ingest.residents import ingest_residents
from ingest.units import ingest_units, known_units

SRC_DIR = Path(__file__).parents[1] / "data" / "out"
OUT_DIR = Path(__file__).parent / "out"


def main(src_dir: Path = SRC_DIR, out_dir: Path = OUT_DIR) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    units = ingest_units(src_dir / "units.csv")
    known = known_units(units.clean)
    residents = ingest_residents(src_dir / "residents.csv", known)
    ledgers = [
        ingest_ledger(src_dir / f"ledger_{code}.csv", code, known)
        for code in sorted({u.building for u in units.clean})
    ]

    write_rows(out_dir / "units.csv", UnitRow, units.clean)
    write_rows(out_dir / "residents.csv", ResidentEntry, residents.clean)
    write_rows(
        out_dir / "ledger.csv", LedgerEntry, [e for r in ledgers for e in r.clean]
    )
    quarantine = units.quarantine + residents.quarantine
    quarantine += [q for r in ledgers for q in r.quarantine]
    write_rows(out_dir / "quarantine.csv", QuarantineRow, quarantine)
    write_report(out_dir, [units.stats, residents.stats, *(r.stats for r in ledgers)])


if __name__ == "__main__":
    main()
