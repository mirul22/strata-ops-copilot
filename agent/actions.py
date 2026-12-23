import hashlib
import json
from typing import Literal

import psycopg
from psycopg.pq import TransactionStatus
from psycopg.types.json import Jsonb

from agent import audit
from agent.models import Action, ChangePayload, TicketPayload
from agent.store import get_action, role_of
from agent.tools import WrongStatus, change_ticket, create_ticket


class NotAllowed(Exception):
    pass


class TicketChanged(Exception):
    pass


def save_pending(
    conn: psycopg.Connection, payload: TicketPayload, message_text: str
) -> str:
    """Safe to repeat: the same message always gives the same id, and the first
    draft saved under it stays."""
    assert payload.message_id
    action_id = action_id_for(payload.message_id, message_text)
    with conn.transaction():
        inserted = conn.execute(
            "INSERT INTO pending_actions (action_id, payload) VALUES (%s, %s)"
            " ON CONFLICT DO NOTHING",
            (action_id, Jsonb(payload.model_dump())),
        ).rowcount
        if inserted:
            action = get_action(conn, action_id)
            audit.log(conn, action, "requested", "agent", "agent")
    return action_id


def action_id_for(message_id: str, message_text: str) -> str:
    content = json.dumps([message_id, message_text])
    return hashlib.sha256(content.encode()).hexdigest()[:16]


def apply(conn: psycopg.Connection, action_id: str) -> int:
    """Create the ticket of an approved action and return its id. If that fails, the
    approval stays, so running this again finishes the job."""
    try:
        return create_ticket(conn, action_id)
    except psycopg.Error as error:
        if not conn.broken:
            action = get_action(conn, action_id)
            manager = action.decided_by or ""
            # The full message can quote the row, so only its kind is kept.
            reason = type(error).__name__
            audit.log(conn, action, "apply_failed", manager, "manager", reason)
        raise


def reject(
    conn: psycopg.Connection, action_id: str, user_id: str, reason: str
) -> Action:
    return decide(conn, action_id, user_id, "rejected", reason)


def decide(
    conn: psycopg.Connection,
    action_id: str,
    user_id: str,
    decision: Literal["approved", "rejected"],
    reason: str = "",
) -> Action:
    """Repeating the same decision changes nothing. The opposite one is refused."""
    if conn.info.transaction_status != TransactionStatus.IDLE:
        # Inside another transaction nothing here would be saved until that ends.
        raise RuntimeError("a decision needs its own transaction")
    recorded = True
    with conn.transaction():
        action = get_action(conn, action_id, lock=True)
        role = role_of(conn, user_id)
        if role != "manager":
            audit.log(
                conn, action, "denied", user_id, role or "unknown", "role_not_allowed"
            )
        elif action.status == "pending":
            recorded = record(conn, action, user_id, decision, reason)
    # Raised only here, because raising inside would undo the audit row.
    if role != "manager":
        raise NotAllowed("only a manager can approve or reject")
    if not recorded:
        raise TicketChanged(
            "The ticket changed after this draft. Reject it and ask again."
        )
    done = ("rejected",) if decision == "rejected" else ("approved", "applied")
    if action.status not in ("pending", *done):
        raise WrongStatus(f"the action is already {action.status}")
    return action


def record(
    conn: psycopg.Connection,
    action: Action,
    user_id: str,
    decision: Literal["approved", "rejected"],
    reason: str,
) -> bool:
    """A change to a ticket is made in the same step as its approval, so nothing can
    come between them. False if the ticket changed first. The draft then still waits,
    and the manager can reject it."""
    change = None
    if decision == "approved" and isinstance(action.payload, ChangePayload):
        change = action.payload
    if change and not change_ticket(conn, change):
        audit.log(conn, action, "apply_failed", user_id, "manager", "ticket_changed")
        return False
    conn.execute(
        "UPDATE pending_actions"
        " SET status = %s, decided_by = %s, decided_at = now() WHERE action_id = %s",
        ("applied" if change else decision, user_id, action.action_id),
    )
    audit.log(conn, action, decision, user_id, "manager", reason)
    if change:
        audit.log(conn, action, "applied", user_id, "manager")
    return True
