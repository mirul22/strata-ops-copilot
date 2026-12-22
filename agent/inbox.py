"""Resident messages that have no ticket draft, so that a person still sees them."""

import datetime as dt
from pathlib import Path
from typing import Literal

import psycopg
from pydantic import BaseModel

from agent import audit
from agent.actions import NotAllowed, action_id_for
from agent.draft import NotFromResident
from agent.graph import text_of
from agent.messages import read_message, read_messages
from agent.models import clean
from agent.store import role_of
from ingest.models import MessageEntry

RESULTS = """
SELECT action_id, event, reason FROM audit_log WHERE event IN ('no_ticket', 'denied')
"""
Why = Literal["not_read", "no_ticket", "refused"]


class HasDraft(Exception):
    pass


class OpenMessage(BaseModel):
    message_id: str
    sent_at: dt.datetime
    building: str
    unit_id: str
    why: Why
    # The agent's reason, empty if it has not read the message.
    reason: str
    message: str


def open_messages(conn: psycopg.Connection, messages: Path) -> list[OpenMessage]:
    """Starts from the messages, not the audit log, which has no row for a message that
    was never read or where the model failed. Oldest first."""
    done = column(conn, "SELECT action_id FROM pending_actions")
    done |= column(conn, "SELECT action_id FROM handled_messages")
    results = {row[0]: row[1:] for row in conn.execute(RESULTS)}
    found = []
    for entry in read_messages(messages):
        action_id = action_id_for(entry.message_id, text_of(entry))
        if entry.sender_role == "resident" and action_id not in done:
            found.append(as_open(entry, results.get(action_id)))
    return sorted(found, key=lambda m: m.sent_at)


def column(conn: psycopg.Connection, query: str) -> set[str]:
    return {row[0] for row in conn.execute(query.encode())}


def as_open(entry: MessageEntry, result: tuple[str, str] | None) -> OpenMessage:
    event, reason = result or ("", "")
    why: Why = "not_read"
    if event:
        why = "refused" if event == "denied" else "no_ticket"
    return OpenMessage(
        message_id=entry.message_id,
        sent_at=entry.sent_at,
        building=entry.building,
        unit_id=entry.unit_id,
        why=why,
        reason=reason,
        message=clean(text_of(entry)),
    )


def mark_handled(
    conn: psycopg.Connection, messages: Path, message_id: str, user_id: str, note: str
) -> None:
    """Doing it again changes nothing. If the message changes later, it is open again,
    because the id covers the text."""
    entry = read_message(message_id, messages)
    if entry.sender_role != "resident":
        raise NotFromResident(f"{message_id} was sent by the office")
    role = role_of(conn, user_id)
    if role != "manager":
        log(conn, entry, "denied", user_id, role or "unknown", "role_not_allowed")
        raise NotAllowed("only a manager can mark a message as handled")
    action_id = action_id_for(message_id, text_of(entry))
    if action_id in column(conn, "SELECT action_id FROM pending_actions"):
        raise HasDraft(f"{message_id} has a ticket draft")
    with conn.transaction():
        inserted = conn.execute(
            "INSERT INTO handled_messages (action_id, message_id, handled_by, note)"
            " VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
            (action_id, message_id, user_id, clean(note)),
        ).rowcount
        if inserted:
            log(conn, entry, "handled", user_id, role, note, action_id)


def log(
    conn: psycopg.Connection,
    entry: MessageEntry,
    event: audit.Event,
    user_id: str,
    role: str,
    reason: str,
    action_id: str | None = None,
) -> None:
    """A refused try has no action id. With one, a later refusal by the agent would
    look like a repeat and not be logged."""
    audit.append(
        conn,
        audit.AuditEvent(
            event=event,
            actor_id=user_id,
            actor_role=role,
            action_id=action_id,
            message_id=entry.message_id,
            unit_id=entry.unit_id,
            requested_by=entry.resident_id,
            reason=reason,
        ),
    )
