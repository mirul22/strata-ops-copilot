"""The only code that writes a ticket. The model never sees or calls it."""

import psycopg

from agent import audit
from agent.models import Action
from agent.store import get_action

INSERT = """
INSERT INTO tickets
    (action_id, building, unit_id, resident_id, category, priority, summary)
VALUES
    (%(action_id)s, %(building)s, %(unit_id)s, %(resident_id)s, %(category)s,
     %(priority)s, %(summary)s)
RETURNING ticket_id
"""


class WrongStatus(Exception):
    pass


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
    values = action.payload.model_dump() | {"action_id": action.action_id}
    row = conn.execute(INSERT, values).fetchone()
    assert row
    return int(row[0])


def find_ticket(conn: psycopg.Connection, action_id: str) -> int:
    row = conn.execute(
        "SELECT ticket_id FROM tickets WHERE action_id = %s", (action_id,)
    ).fetchone()
    assert row
    return int(row[0])
