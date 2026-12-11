import csv
import random
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path

from data.generate.buildings import BUILDINGS, Unit, unknown_units
from data.generate.contractors import TRADES, Contractor
from data.generate.ledger import LEDGER_END, LEDGER_YEAR
from data.generate.residents import AnswerKeyRow

SUMMARIES_CSV = Path(__file__).parents[1] / "seeds" / "ticket_summaries.csv"
CATEGORIES = (*TRADES, "noise", "parking")
PRIORITIES = ("low", "medium", "high")
PRIORITY_WEIGHTS = (50, 35, 15)
TICKETS_PER_UNIT = 0.5
UNKNOWN_UNIT_SHARE = 0.03
CLOSED_SHARE = 0.6
IN_PROGRESS_SHARE = 0.2

Summaries = dict[str, list[str]]


@dataclass(frozen=True)
class Ticket:
    ticket_id: str
    building: str
    unit_label: str
    resident_id: str
    category: str
    summary: str
    priority: str
    status: str
    opened_on: str
    closed_on: str
    contractor_id: str


@dataclass(frozen=True)
class TicketKeyRow:
    ticket_id: str
    issue_id: str
    building: str
    unit_label: str


def load_summaries(path: Path = SUMMARIES_CSV) -> Summaries:
    summaries: Summaries = {category: [] for category in CATEGORIES}
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["category"] not in summaries:
                raise ValueError(f"{path.name}: unknown category '{row['category']}'")
            summaries[row["category"]].append(row["summary"])
    for category, values in summaries.items():
        if not values:
            raise ValueError(f"{path.name} has no {category} summaries")
    return summaries


def usable_contractors(
    contractors: Sequence[Contractor], excluded: set[str]
) -> list[Contractor]:
    """Contractors the office could really assign: none of the planted rows."""
    return [c for c in contractors if c.contractor_id not in excluded and c.trade]


def pick_contractor(
    category: str, building: str, usable: Sequence[Contractor], rng: random.Random
) -> str:
    matching = [
        c for c in usable if c.trade == category and building in c.buildings.split(";")
    ]
    return rng.choice(matching).contractor_id


def new_ticket(
    building: str,
    unit_label: str,
    resident_id: str,
    usable: Sequence[Contractor],
    summaries: Summaries,
    rng: random.Random,
) -> Ticket:
    category = rng.choice(CATEGORIES)
    opened = date(LEDGER_YEAR, 1, 1) + timedelta(
        days=rng.randint(0, (LEDGER_END - date(LEDGER_YEAR, 1, 1)).days)
    )
    roll = rng.random()
    status = (
        "closed"
        if roll < CLOSED_SHARE
        else "in_progress"
        if roll < CLOSED_SHARE + IN_PROGRESS_SHARE
        else "open"
    )
    closed = min(opened + timedelta(days=rng.randint(1, 21)), LEDGER_END)
    contractor = ""
    if category in TRADES and status != "open":
        contractor = pick_contractor(category, building, usable, rng)
    return Ticket(
        ticket_id="",
        building=building,
        unit_label=unit_label,
        resident_id=resident_id,
        category=category,
        summary=rng.choice(summaries[category]),
        priority=rng.choices(PRIORITIES, weights=PRIORITY_WEIGHTS)[0],
        status=status,
        opened_on=opened.isoformat(),
        closed_on=closed.isoformat() if status == "closed" else "",
        contractor_id=contractor,
    )


def generate_tickets(
    units: Sequence[Unit],
    answer_key: Sequence[AnswerKeyRow],
    contractors: Sequence[Contractor],
    planted_contractors: set[str],
    summaries: Summaries,
    rng: random.Random,
) -> tuple[list[Ticket], list[TicketKeyRow]]:
    """The answer key maps residents to their true unit, so each reporter is real."""
    usable = usable_contractors(contractors, planted_contractors)
    residents_by_unit: dict[tuple[str, str], list[str]] = {}
    for row in answer_key:
        residents_by_unit.setdefault((row.building, row.unit_id), []).append(
            row.resident_id
        )
    buildings = {b.code: b for b in BUILDINGS}
    drafts: list[tuple[Ticket, bool]] = []
    for _ in range(int(len(units) * TICKETS_PER_UNIT)):
        if rng.random() < UNKNOWN_UNIT_SHARE:
            unit = rng.choice(unknown_units(buildings[rng.choice(list(buildings))]))
            reporter = ""
            planted = True
        else:
            unit = rng.choice(units)
            reporter = rng.choice(residents_by_unit[(unit.building, unit.unit_id)])
            planted = False
        ticket = new_ticket(
            unit.building, unit.unit_id, reporter, usable, summaries, rng
        )
        drafts.append((ticket, planted))
    drafts.sort(key=lambda d: d[0].opened_on)
    tickets: list[Ticket] = []
    key: list[TicketKeyRow] = []
    for number, (ticket, planted) in enumerate(drafts, 1):
        ticket = replace(ticket, ticket_id=f"T{number:04}")
        tickets.append(ticket)
        if planted:
            key.append(
                TicketKeyRow(
                    ticket.ticket_id, "SI-05", ticket.building, ticket.unit_label
                )
            )
    return tickets, key
