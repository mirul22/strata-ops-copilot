"""The only code that writes a ticket. No model and no tool server calls it."""

from typing import NamedTuple

import psycopg
from psycopg.rows import class_row

from agent import audit
from agent.models import Action, ChangePayload, TicketPayload, TicketState
from agent.store import get_action

INSERT = """
INSERT INTO tickets
    (action_id, building, unit_id, resident_id, category, priority, summary)
VALUES
    (%(action_id)s, %(building)s, %(unit_id)s, %(resident_id)s, %(category)s,
     %(priority)s, %(summary)s)
RETURNING ticket_id
"""


CHANGE = """
UPDATE tickets SET category = %(category)s, priority = %(priority)s,
    status = %(status)s,
    closed_at = CASE WHEN %(status)s <> 'closed' THEN NULL
        ELSE coalesce(closed_at, now()) END
WHERE ticket_id = %(ticket_id)s
"""


class WrongStatus(Exception):
    pass


class NoSuchTicket(Exception):
    pass


class TicketPlace(NamedTuple):
    building: str
    unit_id: str


def create_ticket(conn: psycopg.Connection, action_id: str) -> int:
    """Create the ticket for an approved action, or return the one it already has."""
    with conn.transaction():
        action = get_action(conn, action_id, lock=True)
        if action.status == "applied":
            return find_ticket(conn, action_id)
        if action.status != "approved":
            raise WrongStatus(f"the action is {action.status}, not approved")
        ticket_id = insert_ticket(conn, action)
        conn.execute(
            "UPDATE pending_actions SET status = 'applied' WHERE action_id = %s",
            (action_id,),
        )
        manager = action.decided_by or ""
        audit.log(conn, action, "applied", manager, "manager", f"ticket {ticket_id}")
    return ticket_id


def insert_ticket(conn: psycopg.Connection, action: Action) -> int:
    assert isinstance(action.payload, TicketPayload)
    values = action.payload.model_dump() | {"action_id": action.action_id}
    row = conn.execute(INSERT, values).fetchone()
    assert row
    return int(row[0])


def ticket_state(
    conn: psycopg.Connection, ticket_id: int, *, lock: bool = False
) -> TicketState:
    query = "SELECT category, priority, status FROM tickets WHERE ticket_id = %s"
    with conn.cursor(row_factory=class_row(TicketState)) as cur:
        cur.execute(query + (" FOR UPDATE" if lock else ""), (ticket_id,))
        state = cur.fetchone()
    if state is None:
        raise NoSuchTicket(ticket_id)
    return state


def ticket_place(conn: psycopg.Connection, ticket_id: int) -> TicketPlace:
    query = "SELECT building, unit_id FROM tickets WHERE ticket_id = %s"
    row = conn.execute(query, (ticket_id,)).fetchone()
    if row is None:
        raise NoSuchTicket(ticket_id)
    return TicketPlace(*row)


def change_ticket(conn: psycopg.Connection, change: ChangePayload) -> bool:
    """False if the ticket is no longer as it was when the change was drafted. It must
    run in the transaction that records the approval."""
    if ticket_state(conn, change.ticket_id, lock=True) != change.before:
        return False
    conn.execute(CHANGE, change.after.model_dump() | {"ticket_id": change.ticket_id})
    return True


def ticket_number(conn: psycopg.Connection, action: Action) -> int:
    if isinstance(action.payload, ChangePayload):
        return action.payload.ticket_id
    return find_ticket(conn, action.action_id)


def find_ticket(conn: psycopg.Connection, action_id: str) -> int:
    row = conn.execute(
        "SELECT ticket_id FROM tickets WHERE action_id = %s", (action_id,)
    ).fetchone()
    assert row
    return int(row[0])
