from pathlib import Path

from ingest.csv_io import read_rows
from services.api.tokens import User

RESIDENTS_CSV = Path(__file__).parents[2] / "ingest" / "out" / "residents.csv"


def units_of(resident_id: str, residents_csv: Path) -> list[str]:
    """Such as CEM/B-03-04. A few residents have a unit in two buildings."""
    return sorted(
        {
            f"{row['building']}/{row['unit_id']}"
            for row in read_rows(residents_csv)
            if row["resident_id"] == resident_id
        }
    )


def units_for(user: User, residents_csv: Path) -> list[str]:
    """Empty for a manager, who may use every unit."""
    return units_of(user.user_id, residents_csv) if user.role == "resident" else []
