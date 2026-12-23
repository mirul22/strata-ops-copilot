import datetime as dt
import hashlib
import json
from typing import Any, Literal, NamedTuple

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

from agent.models import CREATE_TICKET, Action, Redacted, TicketPayload

FIRST_HASH = "0" * 64
# Any fixed number works, as long as nothing else in this database uses it.
LOCK_KEY = 7_204_001

SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    id bigint PRIMARY KEY,
    at timestamptz NOT NULL,
    event text NOT NULL,
    actor_id text NOT NULL,
    actor_role text NOT NULL,
    action_id text,
    message_id text,
    unit_id text,
    requested_by text,
    tool text,
    payload jsonb,
    reason text NOT NULL,
    prev_hash text NOT NULL,
    hash text NOT NULL
);
CREATE OR REPLACE FUNCTION refuse_audit_change() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END
$$ LANGUAGE plpgsql;
CREATE OR REPLACE TRIGGER audit_log_append_only
    BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_log
    FOR EACH STATEMENT EXECUTE FUNCTION refuse_audit_change();
"""
INSERT = """
INSERT INTO audit_log
    (id, at, event, actor_id, actor_role, action_id, message_id, unit_id,
     requested_by, tool, payload, reason, prev_hash, hash)
VALUES
    (%(id)s, %(at)s, %(event)s, %(actor_id)s, %(actor_role)s, %(action_id)s,
     %(message_id)s, %(unit_id)s, %(requested_by)s, %(tool)s, %(payload)s,
     %(reason)s, %(prev_hash)s, %(hash)s)
"""


Event = Literal[
    "requested",
    "approved",
    "rejected",
    "applied",
    "apply_failed",
    "denied",
    "no_ticket",
    "handled",
]


class AuditEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    event: Event
    # Redacted because it can be anything typed on the command line.
    actor_id: Redacted
    actor_role: str
    action_id: str | None = None
    message_id: str | None = None
    unit_id: str | None = None
    requested_by: str | None = None
    tool: str | None = None
    payload: TicketPayload | None = None
    reason: Redacted = ""


class Verification(NamedTuple):
    rows: int
    last_hash: str
    problem: str | None


def log(
    conn: psycopg.Connection,
    action: Action,
    event: Event,
    actor_id: str,
    actor_role: str,
    reason: str = "",
) -> None:
    append(
        conn,
        AuditEvent(
            event=event,
            actor_id=actor_id,
            actor_role=actor_role,
            action_id=action.action_id,
            message_id=action.payload.message_id,
            unit_id=action.payload.unit_id,
            requested_by=action.payload.requested_by or action.payload.resident_id,
            tool=CREATE_TICKET,
            payload=action.payload,
            reason=reason,
        ),
    )


def append(conn: psycopg.Connection, event: AuditEvent) -> None:
    """Add one row. The lock is held until the caller's transaction ends, so the
    next writer always sees this row before it reads the last hash."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_KEY,))
        last = conn.execute(
            "SELECT id, hash FROM audit_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
        last_id, last_hash = last or (0, FIRST_HASH)
        row = event.model_dump() | {
            "id": last_id + 1,
            "at": dt.datetime.now(dt.UTC),
            "prev_hash": last_hash,
        }
        row["hash"] = row_hash(row)
        conn.execute(
            INSERT, row | {"payload": row["payload"] and Jsonb(row["payload"])}
        )


def append_once(conn: psycopg.Connection, event: AuditEvent) -> None:
    """For a step that may run again after a crash: skip the row if this action
    already has this event."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_KEY,))
        found = conn.execute(
            "SELECT 1 FROM audit_log WHERE action_id = %s AND event = %s",
            (event.action_id, event.event),
        ).fetchone()
        if not found:
            append(conn, event)


def row_hash(row: dict[str, Any]) -> str:
    """The hash of every column except the hash itself."""
    content = {key: value for key, value in row.items() if key != "hash"}
    content["at"] = row["at"].astimezone(dt.UTC).isoformat()
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


def verify(conn: psycopg.Connection) -> Verification:
    """Finds a changed or missing row. Rows cut off the end leave a valid chain, so
    compare the count and last hash with a copy kept elsewhere."""
    rows = 0
    last_hash = FIRST_HASH
    with conn.cursor(row_factory=dict_row) as cur:
        for row in cur.execute("SELECT * FROM audit_log ORDER BY id"):
            expected = rows + 1
            if row["id"] != expected:
                return Verification(rows, last_hash, f"row {expected} is missing")
            if row["prev_hash"] != last_hash:
                problem = f"row {expected} does not follow the row before it"
                return Verification(rows, last_hash, problem)
            if row["hash"] != row_hash(row):
                return Verification(rows, last_hash, f"row {expected} was changed")
            rows, last_hash = expected, row["hash"]
    return Verification(rows, last_hash, None)
