import datetime as dt
from pathlib import Path

from ingest.contractors import ingest_contractors
from ingest.csv_io import write_rows
from ingest.ledger import ingest_ledger
from ingest.messages import ingest_messages, resident_links, write_messages
from ingest.models import (
    ContractorEntry,
    LedgerEntry,
    QuarantineRow,
    ResidentEntry,
    TicketEntry,
    UnitRow,
)
from ingest.report import write_report
from ingest.residents import ingest_residents
from ingest.tickets import ingest_tickets
from ingest.units import ingest_units, known_units

SRC_DIR = Path(__file__).parents[1] / "data" / "out"
OUT_DIR = Path(__file__).parent / "out"
# The day the office exported this data. Licences and insurance are checked
# against it, so the report does not change from one day to the next.
EXPORTED_ON = dt.date(2026, 6, 30)


def main(src_dir: Path = SRC_DIR, out_dir: Path = OUT_DIR) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    units = ingest_units(src_dir / "units.csv")
    known = known_units(units.clean)
    residents = ingest_residents(src_dir / "residents.csv", known)
    ledgers = [
        ingest_ledger(src_dir / f"ledger_{code}.csv", code, known)
        for code in sorted({u.building for u in units.clean})
    ]
    contractors = ingest_contractors(src_dir / "contractors.csv", EXPORTED_ON)
    tickets = ingest_tickets(
        src_dir / "tickets.csv", known, {c.contractor_id for c in contractors.clean}
    )
    messages = ingest_messages(
        src_dir / "messages.jsonl", known, resident_links(residents.clean)
    )

    write_rows(out_dir / "units.csv", UnitRow, units.clean)
    write_rows(out_dir / "residents.csv", ResidentEntry, residents.clean)
    write_rows(
        out_dir / "ledger.csv", LedgerEntry, [e for r in ledgers for e in r.clean]
    )
    write_rows(out_dir / "contractors.csv", ContractorEntry, contractors.clean)
    write_rows(out_dir / "tickets.csv", TicketEntry, tickets.clean)
    write_messages(out_dir / "messages.jsonl", messages.clean)
    quarantine = units.quarantine + residents.quarantine
    quarantine += [q for r in ledgers for q in r.quarantine]
    quarantine += contractors.quarantine + tickets.quarantine + messages.quarantine
    write_rows(out_dir / "quarantine.csv", QuarantineRow, quarantine)
    write_report(
        out_dir,
        [
            units.stats,
            residents.stats,
            *(r.stats for r in ledgers),
            contractors.stats,
            tickets.stats,
            messages.stats,
        ],
    )


if __name__ == "__main__":
    main()
