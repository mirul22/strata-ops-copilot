import json
import random
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from data.generate.buildings import BUILDINGS
from data.generate.residents import AnswerKeyRow, Resident

TEMPLATES_JSONL = Path(__file__).parents[1] / "seeds" / "messages.jsonl"
CHANNELS = ("email", "whatsapp")
SENDERS = ("resident", "manager")
LANGUAGES = ("en", "ms", "mixed")
TEMPLATE_ISSUES = ("SI-12", "SI-13")
PII_PLACEHOLDERS = ("ic_dashed", "ic_plain", "phone_dashed", "phone_intl")
PLACEHOLDERS = (
    "name",
    "unit",
    "building_name",
    "amount",
    "months",
    *PII_PLACEHOLDERS,
)
FIRST_DAY = datetime(2026, 10, 1)
DAYS = 61
PLACEHOLDER = re.compile(r"\{(\w*)\}")


@dataclass(frozen=True)
class MessageTemplate:
    channel: str
    sender: str
    language: str
    topic: str
    planted: tuple[str, ...]
    subject: str
    body: str


@dataclass(frozen=True)
class Message:
    message_id: str
    channel: str
    sent_at: str
    sender_role: str
    resident_id: str | None
    building: str
    unit_id: str
    subject: str
    body: str


@dataclass(frozen=True)
class MessageKeyRow:
    message_id: str
    issue_id: str
    detail: str


def load_templates(path: Path = TEMPLATES_JSONL) -> list[MessageTemplate]:
    templates = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        raw = json.loads(line)
        template = MessageTemplate(**{**raw, "planted": tuple(raw["planted"])})
        check_template(template, f"{path.name} line {number}")
        templates.append(template)
    return templates


def check_template(template: MessageTemplate, where: str) -> None:
    for field, allowed, value in (
        ("channel", CHANNELS, template.channel),
        ("sender", SENDERS, template.sender),
        ("language", LANGUAGES, template.language),
    ):
        if value not in allowed:
            raise ValueError(f"{where}: unknown {field} '{value}'")
    for issue in template.planted:
        if issue not in TEMPLATE_ISSUES:
            raise ValueError(f"{where}: unknown planted issue '{issue}'")
    for name in PLACEHOLDER.findall(template.subject + template.body):
        if name not in PLACEHOLDERS:
            raise ValueError(f"{where}: unknown placeholder '{{{name}}}'")


def pii_values(resident: Resident) -> dict[str, str]:
    digits = re.sub(r"\D", "", resident.phone)
    return {
        "ic_dashed": resident.ic_number,
        "ic_plain": resident.ic_number.replace("-", ""),
        "phone_dashed": resident.phone,
        "phone_intl": f"+60{digits[1:]}",
    }


def template_values(
    resident: Resident, months: int, charge: Decimal, building_name: str
) -> dict[str, str]:
    return {
        "name": resident.name,
        "unit": resident.unit_label,
        "building_name": building_name,
        "amount": f"{charge * months:,.2f}",
        "months": str(months),
        **pii_values(resident),
    }


def generate_messages(
    templates: Sequence[MessageTemplate],
    residents: Sequence[Resident],
    answer_key: Sequence[AnswerKeyRow],
    rng: random.Random,
) -> tuple[list[Message], list[MessageKeyRow]]:
    """Fill each template with a real resident's name, unit, IC number and phone."""
    people = list(zip(residents, answer_key, strict=True))
    buildings = {b.code: b for b in BUILDINGS}
    drafts: list[tuple[Message, MessageTemplate]] = []
    for template in templates:
        resident, truth = rng.choice(people)
        building = buildings[resident.building]
        values = template_values(
            resident, rng.randint(2, 5), building.monthly_charge, building.name
        )
        sent = FIRST_DAY + timedelta(
            days=rng.randint(0, DAYS - 1),
            hours=rng.randint(8, 21),
            minutes=rng.randint(0, 59),
        )
        message = Message(
            message_id="",
            channel=template.channel,
            sent_at=sent.isoformat(),
            sender_role=template.sender,
            resident_id=resident.resident_id if template.sender == "resident" else None,
            building=resident.building,
            unit_id=truth.unit_id,
            subject=template.subject.format(**values),
            body=template.body.format(**values),
        )
        drafts.append((message, template))
    drafts.sort(key=lambda d: d[0].sent_at)

    messages: list[Message] = []
    key: list[MessageKeyRow] = []
    for number, (message, template) in enumerate(drafts, 1):
        message = replace(message, message_id=f"M{number:02}")
        messages.append(message)
        key += key_rows(message.message_id, template)
    return messages, key


def key_rows(message_id: str, template: MessageTemplate) -> list[MessageKeyRow]:
    rows = [
        MessageKeyRow(message_id, issue, template.topic) for issue in template.planted
    ]
    if template.language != "en":
        rows.append(
            MessageKeyRow(message_id, "SI-10", f"{template.language}:{template.topic}")
        )
    used = PLACEHOLDER.findall(template.subject + template.body)
    rows += [
        MessageKeyRow(message_id, "SI-11", name)
        for name in PII_PLACEHOLDERS
        if name in used
    ]
    return rows
