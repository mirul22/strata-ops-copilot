"""Tickets that a person asks for directly, such as after a phone call. They wait for
the manager like a draft from a message, but no model and no saved run is involved."""

import secrets

import psycopg
from psycopg.types.json import Jsonb

from agent import audit
from agent.draft import CLAIM_REASON, CLAIMS
from agent.models import CREATE_TICKET, TicketPayload
from agent.store import get_action

# Any fixed number works, as long as nothing else in this database uses it.
REQUEST_LOCK = 7_204_002


class ClaimsDecision(Exception):
    pass


def save_request(
    conn: psycopg.Connection, payload: TicketPayload, user_id: str, role: str
) -> str:
    """Sending the same request twice gives one draft, as long as the first one is
    still waiting. Later it is a new request, because a fault can come back."""
    if CLAIMS.search(payload.summary):
        log_denied(conn, payload.unit_id, user_id, role, CLAIM_REASON)
        raise ClaimsDecision
    asked = payload.model_copy(update={"requested_by": user_id})
    content = Jsonb(asked.model_dump())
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
    conn: psycopg.Connection, unit_id: str, user_id: str, role: str, reason: str
) -> None:
    audit.append(
        conn,
        audit.AuditEvent(
            event="denied",
            actor_id=user_id,
            actor_role=role,
            unit_id=unit_id,
            requested_by=user_id,
            tool=CREATE_TICKET,
            reason=reason,
        ),
    )
