from pathlib import Path

from ingest.csv_io import read_rows

RESIDENTS_CSV = Path(__file__).parents[2] / "ingest" / "out" / "residents.csv"


def units_of(resident_id: str, residents_csv: Path) -> list[str]:
    """Such as CEM/B-03-04. A few residents have a unit in two buildings."""
    try:
        rows = read_rows(residents_csv)
    except FileNotFoundError:
        raise SystemExit(
            "The resident list is missing. Run python -m ingest first."
        ) from None
    return sorted(
        {
            f"{row['building']}/{row['unit_id']}"
            for row in rows
            if row["resident_id"] == resident_id
        }
    )
