from collections.abc import Callable

import psycopg
import pytest

from agent import store
from agent.actions import NotAllowed, apply, decide, reject, save_pending
from agent.audit import verify
from agent.models import TicketPayload
from agent.store import UnknownAction
from agent.tools import WrongStatus, create_ticket

RunTogether = Callable[..., list[object]]


def approve(conn: psycopg.Connection, action: str, user: str) -> int:
    decide(conn, action, user, "approved")
    return apply(conn, action)


def tickets(conn: psycopg.Connection) -> int:
    row = conn.execute("SELECT count(*) FROM tickets").fetchone()
    return row[0] if row else 0


def status(conn: psycopg.Connection, action: str) -> str:
    return store.get_action(conn, action).status


def events(conn: psycopg.Connection) -> list[str]:
    rows = conn.execute("SELECT event FROM audit_log ORDER BY id").fetchall()
    assert verify(conn).problem is None
    return [row[0] for row in rows]


def lock(action: str) -> Callable[[psycopg.Connection], object]:
    return lambda conn: store.get_action(conn, action, lock=True)


def block(conn: psycopg.Connection, table: str, rule: str) -> None:
    conn.execute(
        f"ALTER TABLE {table} ADD CONSTRAINT blocked CHECK ({rule}) NOT VALID".encode()
    )


def unblock(conn: psycopg.Connection, table: str) -> None:
    conn.execute(f"ALTER TABLE {table} DROP CONSTRAINT blocked".encode())


def test_save_pending_creates_no_ticket(conn: psycopg.Connection, action: str) -> None:
    assert (status(conn, action), tickets(conn)) == ("pending", 0)


def test_saving_the_same_message_again_changes_nothing(
    conn: psycopg.Connection, action: str, payload: TicketPayload
) -> None:
    other = payload.model_copy(update={"summary": "a different draft"})
    assert save_pending(conn, other, "paip dapur bocor teruk") == action
    assert store.get_action(conn, action).payload == payload
    assert events(conn) == ["requested"]


def test_saving_again_does_not_reopen_a_rejected_action(
    conn: psycopg.Connection, action: str, payload: TicketPayload
) -> None:
    reject(conn, action, "MGR01", "duplicate")
    save_pending(conn, payload, "paip dapur bocor teruk")
    assert status(conn, action) == "rejected"


def test_approve_creates_the_ticket_from_the_draft(
    conn: psycopg.Connection, action: str, payload: TicketPayload
) -> None:
    approve(conn, action, "MGR01")
    row = conn.execute(
        "SELECT building, unit_id, resident_id, category, priority, summary, status"
        " FROM tickets"
    ).fetchone()
    saved = payload.model_dump(exclude={"message_id", "requested_by"})
    assert row == (*saved.values(), "open")


def test_approve_logs_both_steps_with_the_manager(
    conn: psycopg.Connection, action: str
) -> None:
    approve(conn, action, "MGR01")
    assert events(conn) == ["requested", "approved", "applied"]
    rows = conn.execute("SELECT actor_id FROM audit_log WHERE id > 1").fetchall()
    assert rows == [("MGR01",), ("MGR01",)]


def test_approving_twice_gives_one_ticket(
    conn: psycopg.Connection, action: str
) -> None:
    assert approve(conn, action, "MGR01") == approve(conn, action, "MGR01")
    assert tickets(conn) == 1
    assert events(conn) == ["requested", "approved", "applied"]


def test_two_approvals_at_once_give_one_ticket(
    conn: psycopg.Connection, action: str, run_together: RunTogether
) -> None:
    results = run_together(
        lock(action),
        lambda c: approve(c, action, "MGR01"),
        lambda c: approve(c, action, "MGR01"),
    )
    assert results == [1, 1]
    assert tickets(conn) == 1
    assert events(conn) == ["requested", "approved", "applied"]


def test_approve_and_reject_at_once_have_one_winner(
    conn: psycopg.Connection, action: str, run_together: RunTogether
) -> None:
    results = run_together(
        lock(action),
        lambda c: approve(c, action, "MGR01"),
        lambda c: reject(c, action, "MGR01", "duplicate"),
    )
    assert sum(isinstance(r, WrongStatus) for r in results) == 1
    assert tickets(conn) == (status(conn, action) == "applied")


@pytest.mark.parametrize("user", ["R0001", "NOBODY", "mgr01", ""])
def test_only_a_manager_can_approve(
    conn: psycopg.Connection, action: str, user: str
) -> None:
    with pytest.raises(NotAllowed):
        approve(conn, action, user)
    assert (status(conn, action), tickets(conn)) == ("pending", 0)
    assert events(conn) == ["requested", "denied"]


def test_only_a_manager_can_reject(conn: psycopg.Connection, action: str) -> None:
    with pytest.raises(NotAllowed):
        reject(conn, action, "R0001", "not needed")
    assert status(conn, action) == "pending"
    assert events(conn) == ["requested", "denied"]


def test_resident_is_denied_after_the_manager_approved(
    conn: psycopg.Connection, action: str
) -> None:
    approve(conn, action, "MGR01")
    with pytest.raises(NotAllowed):
        approve(conn, action, "R0001")


def test_rejected_action_creates_nothing_and_is_logged(
    conn: psycopg.Connection, action: str
) -> None:
    reject(conn, action, "MGR01", "duplicate")
    assert (status(conn, action), tickets(conn)) == ("rejected", 0)
    assert events(conn) == ["requested", "rejected"]


def test_rejected_action_cannot_be_approved(
    conn: psycopg.Connection, action: str
) -> None:
    reject(conn, action, "MGR01", "duplicate")
    with pytest.raises(WrongStatus):
        approve(conn, action, "MGR01")
    assert tickets(conn) == 0


def test_applied_action_cannot_be_rejected(
    conn: psycopg.Connection, action: str
) -> None:
    approve(conn, action, "MGR01")
    with pytest.raises(WrongStatus):
        reject(conn, action, "MGR01", "too late")
    assert status(conn, action) == "applied"


def test_unknown_action_is_reported(conn: psycopg.Connection) -> None:
    with pytest.raises(UnknownAction):
        approve(conn, "nope", "MGR01")


def test_ticket_cannot_be_created_before_approval(
    conn: psycopg.Connection, action: str
) -> None:
    with pytest.raises(WrongStatus):
        create_ticket(conn, action)
    assert tickets(conn) == 0


def test_failed_apply_keeps_the_approval_and_can_be_finished(
    conn: psycopg.Connection, action: str
) -> None:
    block(conn, "tickets", "false")
    with pytest.raises(psycopg.errors.CheckViolation):
        approve(conn, action, "MGR01")
    assert (status(conn, action), tickets(conn)) == ("approved", 0)
    unblock(conn, "tickets")
    approve(conn, action, "MGR01")
    assert (status(conn, action), tickets(conn)) == ("applied", 1)
    assert events(conn) == ["requested", "approved", "apply_failed", "applied"]


def test_no_ticket_is_left_when_its_audit_row_fails(
    conn: psycopg.Connection, action: str
) -> None:
    block(conn, "audit_log", "event <> 'applied'")
    with pytest.raises(psycopg.errors.CheckViolation):
        approve(conn, action, "MGR01")
    assert (status(conn, action), tickets(conn)) == ("approved", 0)


def test_database_refuses_a_second_ticket_for_one_action(
    conn: psycopg.Connection, action: str
) -> None:
    approve(conn, action, "MGR01")
    conn.execute("UPDATE pending_actions SET status = 'approved'")
    with pytest.raises(psycopg.errors.UniqueViolation):
        create_ticket(conn, action)
    assert tickets(conn) == 1


def test_approve_refuses_to_run_inside_another_transaction(
    conn: psycopg.Connection, action: str
) -> None:
    with conn.transaction(), pytest.raises(RuntimeError):
        approve(conn, action, "MGR01")


def test_ic_and_phone_numbers_are_never_saved(
    conn: psycopg.Connection, payload: TicketPayload
) -> None:
    fields = payload.model_dump() | {"summary": "Leak, call 012-345 6789"}
    action = save_pending(conn, TicketPayload(**fields), "IC 900101-14-5678")
    reject(conn, action, "MGR01", "IC 900101145678 is wrong")
    rows = conn.execute(
        "SELECT p::text FROM pending_actions p"
        " UNION ALL SELECT a::text FROM audit_log a"
    ).fetchall()
    text = " ".join(row[0] for row in rows)
    assert "[PHONE]" in text and "[IC]" in text
    assert "345 6789" not in text and "5678" not in text
