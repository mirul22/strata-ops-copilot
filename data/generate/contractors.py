import csv
import random
import re
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path

from data.generate.buildings import BUILDINGS
from data.generate.ledger import LEDGER_END
from data.generate.residents import Names, build_name

CONTRACTORS_CSV = Path(__file__).parents[1] / "seeds" / "contractors.csv"
TRADES = ("lift", "plumbing", "electrical", "cleaning", "pest", "landscaping")
EXPIRY_START = date(2027, 1, 1)
EXPIRY_DAYS = 730


@dataclass(frozen=True)
class Contractor:
    contractor_id: str
    name: str
    trade: str
    contact_name: str
    phone: str
    email: str
    buildings: str
    licence_expiry: str
    insurance_expiry: str


@dataclass(frozen=True)
class ContractorKeyRow:
    issue_id: str
    contractor_id: str
    detail: str


def load_contractor_seeds(path: Path = CONTRACTORS_CSV) -> list[tuple[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        rows = [(r["name"].strip(), r["trade"].strip()) for r in csv.DictReader(f)]
    for name, trade in rows:
        if not name:
            raise ValueError(f"{path.name} has a row with no name")
        if trade not in TRADES:
            raise ValueError(f"{path.name}: {name} has unknown trade '{trade}'")
    return rows


def phone_number(rng: random.Random) -> str:
    """A fake mobile number, written as 012-345 6789 or +60123456789 (SI-11)."""
    prefix, rest = f"1{rng.randint(0, 9)}", str(rng.randint(1000000, 9999999))
    if rng.random() < 0.5:
        return f"0{prefix}-{rest[:3]} {rest[3:]}"
    return f"+60{prefix}{rest}"


def phone_format(phone: str) -> str:
    return "phone_intl" if phone.startswith("+") else "phone_dashed"


def email_for(name: str) -> str:
    words = re.sub(r"[^a-z ]", "", name.lower()).split()
    return f"ops@{''.join(words[:2])}.example"


def future_date(rng: random.Random) -> str:
    return (EXPIRY_START + timedelta(days=rng.randint(0, EXPIRY_DAYS))).isoformat()


def past_date(rng: random.Random) -> str:
    return (LEDGER_END - timedelta(days=rng.randint(30, 300))).isoformat()


def coverage(index_in_trade: int, rng: random.Random) -> str:
    """The first contractor of each trade covers every building."""
    codes = [b.code for b in BUILDINGS]
    if index_in_trade > 0:
        codes = sorted(rng.sample(codes, rng.randint(1, 2)))
    return ";".join(codes)


def base_contractors(
    seeds: list[tuple[str, str]], names: Names, rng: random.Random
) -> list[Contractor]:
    rows: list[Contractor] = []
    seen_per_trade: dict[str, int] = {}
    for number, (name, trade) in enumerate(seeds, 1):
        index = seen_per_trade.get(trade, 0)
        seen_per_trade[trade] = index + 1
        rows.append(
            Contractor(
                contractor_id=f"C{number:03}",
                name=name,
                trade=trade,
                contact_name=build_name(names, rng),
                phone=phone_number(rng),
                email=email_for(name),
                buildings=coverage(index, rng),
                licence_expiry=future_date(rng),
                insurance_expiry=future_date(rng),
            )
        )
    return rows


def generate_contractors(
    seeds: list[tuple[str, str]], names: Names, rng: random.Random
) -> tuple[list[Contractor], list[ContractorKeyRow]]:
    rows = base_contractors(seeds, names, rng)
    # The first contractor of each trade keeps full coverage, so it is never planted.
    candidates = [i for i in range(len(rows)) if i % 3 != 0]
    licence, insurance, no_trade, no_phone, original = rng.sample(candidates, 5)
    plants = {
        licence: ("SI-14", "licence_expired", {"licence_expiry": past_date(rng)}),
        insurance: ("SI-14", "insurance_expired", {"insurance_expiry": past_date(rng)}),
        no_trade: ("SI-15", "missing_trade", {"trade": ""}),
        no_phone: ("SI-15", "missing_phone", {"phone": ""}),
    }
    key: list[ContractorKeyRow] = []
    for index, (issue, detail, changes) in plants.items():
        rows[index] = replace(rows[index], **changes)
        key.append(ContractorKeyRow(issue, rows[index].contractor_id, detail))

    source = rows[original]
    # Same company typed differently, with the same phone.
    copy = replace(
        source,
        contractor_id=f"C{len(rows) + 1:03}",
        name=source.name.upper().replace("SDN BHD", "SDN. BHD."),
    )
    rows.append(copy)
    key.append(
        ContractorKeyRow(
            "SI-15", copy.contractor_id, f"duplicate_of:{source.contractor_id}"
        )
    )
    key += [
        ContractorKeyRow("SI-11", r.contractor_id, phone_format(r.phone))
        for r in rows
        if r.phone
    ]
    return rows, sorted(key, key=lambda k: (k.issue_id, k.contractor_id))
