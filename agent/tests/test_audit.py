from collections.abc import Callable

import psycopg
import pytest

from agent.audit import AuditEvent, append, append_once, verify

RunTogether = Callable[..., list[object]]


def event(reason: str = "") -> AuditEvent:
    return AuditEvent(
        event="denied", actor_id="R0001", actor_role="resident", reason=reason
    )


@pytest.fixture
def log(conn: psycopg.Connection) -> psycopg.Connection:
    for number in range(1, 5):
        append(conn, event(f"row {number}"))
    return conn


def tamper(conn: psycopg.Connection, statement: str) -> None:
    """What someone with full database access could do."""
    conn.execute("ALTER TABLE audit_log DISABLE TRIGGER ALL")
    conn.execute(statement.encode())
    conn.execute("ALTER TABLE audit_log ENABLE TRIGGER ALL")


def test_verify_accepts_an_untouched_log(log: psycopg.Connection) -> None:
    result = verify(log)
    assert (result.problem, result.rows) == (None, 4)


def test_verify_accepts_an_empty_log(conn: psycopg.Connection) -> None:
    assert verify(conn).problem is None


def test_verify_works_in_another_time_zone(log: psycopg.Connection) -> None:
    log.execute("SET TIME ZONE 'Asia/Kuala_Lumpur'")
    assert verify(log).problem is None


@pytest.mark.parametrize(
    "change",
    [
        "reason = 'changed'",
        "actor_id = 'MGR01'",
        "actor_role = 'manager'",
        "event = 'approved'",
        "at = at + interval '1 second'",
        'payload = \'{"category": "lift"}\'',
        "unit_id = 'A-01-01'",
        "action_id = 'x'",
        "message_id = 'M99'",
        "requested_by = 'R0002'",
        "tool = 'x'",
        "hash = repeat('0', 64)",
        "prev_hash = repeat('0', 64)",
    ],
)
def test_verify_finds_a_changed_row(log: psycopg.Connection, change: str) -> None:
    tamper(log, f"UPDATE audit_log SET {change} WHERE id = 2")
    assert "row 2" in (verify(log).problem or "")


@pytest.mark.parametrize("deleted", [1, 2, 3])
def test_verify_finds_a_deleted_row(log: psycopg.Connection, deleted: int) -> None:
    tamper(log, f"DELETE FROM audit_log WHERE id = {deleted}")
    assert f"row {deleted}" in (verify(log).problem or "")


def test_verify_finds_a_deleted_row_after_renumbering(log: psycopg.Connection) -> None:
    tamper(log, "DELETE FROM audit_log WHERE id = 2")
    tamper(log, "UPDATE audit_log SET id = 2 WHERE id = 3")
    assert "row 2" in (verify(log).problem or "")


def test_cut_off_end_shows_only_in_the_count_and_hash(log: psycopg.Connection) -> None:
    before = verify(log)
    tamper(log, "DELETE FROM audit_log WHERE id = 4")
    after = verify(log)
    assert after.problem is None
    assert (after.rows, after.last_hash) != (before.rows, before.last_hash)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_log SET reason = 'x'",
        "DELETE FROM audit_log",
        "TRUNCATE audit_log",
    ],
)
def test_database_refuses_to_change_the_log(
    log: psycopg.Connection, statement: str
) -> None:
    with pytest.raises(psycopg.errors.RaiseException, match="append-only"):
        log.execute(statement.encode())


def test_writers_at_once_leave_a_valid_chain(
    log: psycopg.Connection, run_together: RunTogether
) -> None:
    run_together(
        lambda c: append(c, event("first")),
        lambda c: append(c, event("second")),
        lambda c: append(c, event("third")),
    )
    result = verify(log)
    assert (result.problem, result.rows) == (None, 7)


def test_rolled_back_event_leaves_no_gap(log: psycopg.Connection) -> None:
    with log.transaction(force_rollback=True):
        append(log, event("never happened"))
    append(log, event())
    result = verify(log)
    assert (result.problem, result.rows) == (None, 5)


def test_ic_and_phone_numbers_are_masked(conn: psycopg.Connection) -> None:
    append(conn, event("call 012-345 6789, IC 900101-14-5678"))
    row = conn.execute("SELECT reason FROM audit_log").fetchone()
    assert row == ("call [PHONE], IC [IC]",)


def test_ic_number_typed_as_a_user_id_is_masked(conn: psycopg.Connection) -> None:
    append(conn, AuditEvent(event="denied", actor_id="900101-14-5678", actor_role=""))
    assert conn.execute("SELECT actor_id FROM audit_log").fetchone() == ("[IC]",)


def test_append_once_adds_the_same_event_once(conn: psycopg.Connection) -> None:
    once = AuditEvent(
        event="no_ticket", actor_id="agent", actor_role="agent", action_id="a"
    )
    append_once(conn, once)
    append_once(conn, once)
    append_once(conn, once.model_copy(update={"action_id": "b"}))
    assert verify(conn).rows == 2
