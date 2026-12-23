"""Changing a ticket: the draft, the approval, and a ticket that changed meanwhile."""

from collections.abc import Callable

import psycopg
import pytest

from agent import store
from agent.__main__ import main
from agent.actions import NotAllowed, TicketChanged, decide, reject, save_pending
from agent.models import CHANGE_TICKET, ChangePayload, TicketPayload, TicketState
from agent.requests import save_change
from agent.tests.test_actions import approve, block, events, status, unblock
from agent.tools import NoSuchTicket, WrongStatus, ticket_state
from ingest.__main__ import OUT_DIR

RunTogether = Callable[..., list[object]]
OPEN = TicketState(category="plumbing", priority="high", status="open")
CLOSED = OPEN.model_copy(update={"status": "closed"})


@pytest.fixture
def ticket(conn: psycopg.Connection, action: str) -> int:
    return approve(conn, action, "MGR01")


def draft(
    conn: psycopg.Connection,
    ticket: int,
    after: TicketState,
    before: TicketState = OPEN,
) -> str:
    change = ChangePayload(
        ticket_id=ticket,
        building="CEM",
        unit_id="B-14-03",
        before=before,
        after=after,
        requested_by="MGR01",
    )
    return save_change(conn, change, "manager")


def closed_at(conn: psycopg.Connection) -> object:
    row = conn.execute("SELECT closed_at FROM tickets").fetchone()
    assert row
    return row[0]


def test_a_draft_leaves_the_ticket_alone(conn: psycopg.Connection, ticket: int) -> None:
    change = draft(conn, ticket, CLOSED)
    assert status(conn, change) == "pending"
    assert ticket_state(conn, ticket) == OPEN


def test_the_same_change_twice_gives_one_draft(
    conn: psycopg.Connection, ticket: int
) -> None:
    assert draft(conn, ticket, CLOSED) == draft(conn, ticket, CLOSED)


def test_approving_changes_the_ticket_in_one_step(
    conn: psycopg.Connection, ticket: int
) -> None:
    change = draft(conn, ticket, CLOSED)
    decide(conn, change, "MGR01", "approved")
    assert status(conn, change) == "applied"
    assert ticket_state(conn, ticket) == CLOSED
    assert events(conn)[-3:] == ["requested", "approved", "applied"]


def test_the_log_names_the_tool(conn: psycopg.Connection, ticket: int) -> None:
    decide(conn, draft(conn, ticket, CLOSED), "MGR01", "approved")
    rows = conn.execute("SELECT tool FROM audit_log ORDER BY id DESC LIMIT 3")
    assert {row[0] for row in rows} == {CHANGE_TICKET}


def test_only_the_named_ticket_changes(
    conn: psycopg.Connection, ticket: int, payload: TicketPayload
) -> None:
    second = save_pending(conn, payload, "another message")
    other = approve(conn, second, "MGR01")
    decide(conn, draft(conn, ticket, CLOSED), "MGR01", "approved")
    assert ticket_state(conn, other) == OPEN


def test_a_ticket_that_changed_is_not_overwritten(
    conn: psycopg.Connection, ticket: int
) -> None:
    low = OPEN.model_copy(update={"priority": "low"})
    first, second = draft(conn, ticket, low), draft(conn, ticket, CLOSED)
    decide(conn, first, "MGR01", "approved")
    with pytest.raises(TicketChanged):
        decide(conn, second, "MGR01", "approved")
    assert ticket_state(conn, ticket) == low
    assert status(conn, second) == "pending"
    assert events(conn)[-1] == "apply_failed"


def test_a_stale_draft_can_be_rejected(conn: psycopg.Connection, ticket: int) -> None:
    stale = draft(conn, ticket, CLOSED, before=CLOSED)
    reject(conn, stale, "MGR01", "ticket changed")
    assert status(conn, stale) == "rejected"


def test_rejecting_leaves_the_ticket_alone(
    conn: psycopg.Connection, ticket: int
) -> None:
    reject(conn, draft(conn, ticket, CLOSED), "MGR01", "not yet")
    assert ticket_state(conn, ticket) == OPEN


def test_a_resident_cannot_approve_a_change(
    conn: psycopg.Connection, ticket: int
) -> None:
    with pytest.raises(NotAllowed):
        decide(conn, draft(conn, ticket, CLOSED), "R0001", "approved")
    assert ticket_state(conn, ticket) == OPEN


def test_approving_twice_changes_the_ticket_once(
    conn: psycopg.Connection, ticket: int
) -> None:
    change = draft(conn, ticket, CLOSED)
    decide(conn, change, "MGR01", "approved")
    decide(conn, draft(conn, ticket, OPEN, before=CLOSED), "MGR01", "approved")
    decide(conn, change, "MGR01", "approved")
    assert ticket_state(conn, ticket) == OPEN


def test_a_change_cannot_be_rejected_after_it_is_made(
    conn: psycopg.Connection, ticket: int
) -> None:
    change = draft(conn, ticket, CLOSED)
    decide(conn, change, "MGR01", "approved")
    with pytest.raises(WrongStatus):
        reject(conn, change, "MGR01", "too late")


def test_two_changes_at_the_same_moment_apply_only_one(
    conn: psycopg.Connection, ticket: int, run_together: RunTogether
) -> None:
    low = OPEN.model_copy(update={"priority": "low"})
    drafts = [draft(conn, ticket, low), draft(conn, ticket, CLOSED)]
    results = run_together(
        lambda other: ticket_state(other, ticket, lock=True),
        lambda own: decide(own, drafts[0], "MGR01", "approved"),
        lambda own: decide(own, drafts[1], "MGR01", "approved"),
    )
    assert sum(isinstance(result, TicketChanged) for result in results) == 1
    assert sorted(status(conn, d) for d in drafts) == ["applied", "pending"]


def test_a_failed_log_undoes_the_change(conn: psycopg.Connection, ticket: int) -> None:
    change = draft(conn, ticket, CLOSED)
    block(conn, "audit_log", "event <> 'applied'")
    with pytest.raises(psycopg.errors.CheckViolation):
        decide(conn, change, "MGR01", "approved")
    unblock(conn, "audit_log")
    assert (status(conn, change), ticket_state(conn, ticket)) == ("pending", OPEN)


def test_closing_sets_the_date_and_reopening_clears_it(
    conn: psycopg.Connection, ticket: int
) -> None:
    decide(conn, draft(conn, ticket, CLOSED), "MGR01", "approved")
    assert closed_at(conn) is not None
    decide(conn, draft(conn, ticket, OPEN, before=CLOSED), "MGR01", "approved")
    assert closed_at(conn) is None


def test_changing_a_closed_ticket_keeps_the_closing_date(
    conn: psycopg.Connection, ticket: int
) -> None:
    decide(conn, draft(conn, ticket, CLOSED), "MGR01", "approved")
    first = closed_at(conn)
    low = CLOSED.model_copy(update={"priority": "low"})
    decide(conn, draft(conn, ticket, low, before=CLOSED), "MGR01", "approved")
    assert closed_at(conn) == first


def test_a_missing_ticket_is_an_error(conn: psycopg.Connection) -> None:
    with pytest.raises(NoSuchTicket):
        ticket_state(conn, 99)


def test_urgent_changes_are_listed_first(conn: psycopg.Connection, ticket: int) -> None:
    low = OPEN.model_copy(update={"priority": "low"})
    later, urgent = draft(conn, ticket, low), draft(conn, ticket, CLOSED)
    assert [a.action_id for a in store.open_actions(conn)] == [urgent, later]


def test_commands_show_and_approve_a_change(
    conn: psycopg.Connection,
    ticket: int,
    url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    change = draft(conn, ticket, CLOSED)
    main(["pending"])
    assert f"change ticket {ticket}: status open to closed" in capsys.readouterr().out
    main(["approve", change, "--as", "MGR01"], OUT_DIR)
    assert f"ticket {ticket}" in capsys.readouterr().out


def test_command_says_what_to_do_with_a_stale_draft(
    conn: psycopg.Connection, ticket: int, url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    stale = draft(conn, ticket, OPEN, before=CLOSED)
    with pytest.raises(SystemExit, match="Reject it and ask again"):
        main(["approve", stale, "--as", "MGR01"], OUT_DIR)


def test_setup_updates_a_table_from_before_closing_dates(
    conn: psycopg.Connection, ticket: int
) -> None:
    conn.execute("ALTER TABLE tickets DROP COLUMN closed_at")
    store.create_tables(conn)
    decide(conn, draft(conn, ticket, CLOSED), "MGR01", "approved")
    assert closed_at(conn) is not None
