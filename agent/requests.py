"""Tickets and changes that a person asks for directly, not in a message. They wait for
the manager like a draft from a message, but no model and no saved run is involved."""

import secrets

import psycopg
from psycopg.types.json import Jsonb

from agent import audit
from agent.draft import CLAIM_REASON, CLAIMS
from agent.models import CREATE_TICKET, ChangePayload, Payload, TicketPayload
from agent.store import get_action

# Any fixed number works, as long as nothing else in this database uses it.
REQUEST_LOCK = 7_204_002


class ClaimsDecision(Exception):
    pass


def save_request(
    conn: psycopg.Connection, payload: TicketPayload, user_id: str, role: str
) -> str:
    if CLAIMS.search(payload.summary):
        log_denied(conn, payload.unit_id, user_id, role, CLAIM_REASON)
        raise ClaimsDecision
    asked = payload.model_copy(update={"requested_by": user_id})
    return save_once(conn, asked, user_id, role)


def save_change(conn: psycopg.Connection, change: ChangePayload, role: str) -> str:
    return save_once(conn, change, change.requested_by, role)


def save_once(
    conn: psycopg.Connection, payload: Payload, user_id: str, role: str
) -> str:
    """Sending the same request twice gives one draft, as long as the first one is
    still waiting. Later it is a new request, because a fault can come back."""
    content = Jsonb(payload.model_dump())
    with conn.transaction():
        # Two at the same moment would otherwise both find nothing.
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (REQUEST_LOCK,))
        waiting = conn.execute(
            "SELECT action_id FROM pending_actions"
            " WHERE status IN ('pending', 'approved') AND payload = %s",
            (content,),
        ).fetchone()
        if waiting:
            return str(waiting[0])
        action_id = secrets.token_hex(8)
        conn.execute(
            "INSERT INTO pending_actions (action_id, payload) VALUES (%s, %s)",
            (action_id, content),
        )
        audit.log(conn, get_action(conn, action_id), "requested", user_id, role)
    return action_id


def log_denied(
    conn: psycopg.Connection,
    unit_id: str | None,
    user_id: str,
    role: str,
    reason: str,
    tool: str = CREATE_TICKET,
) -> None:
    audit.append(
        conn,
        audit.AuditEvent(
            event="denied",
            actor_id=user_id,
            actor_role=role,
            unit_id=unit_id,
            requested_by=user_id,
            tool=tool,
            reason=reason,
        ),
    )
