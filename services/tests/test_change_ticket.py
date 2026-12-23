"""Changing a ticket through the API, the MCP server and the property API, all real."""

import asyncio
import datetime
from typing import Any

import httpx2
import psycopg
import pytest

from services.api.office_tools import call_tool
from services.api.tokens import make_mcp_token
from services.tests.conftest import KEY, SECRET
from services.tests.test_open_ticket import (
    ASKED,
    MANAGER,
    RESIDENT,
    Post,
    count,
    post,
)

__all__ = ["post"]
TOOL = "create_or_triage_ticket"


@pytest.fixture
def ticket(post: Post) -> int:
    _, draft = post(RESIDENT, "/tickets", ASKED)
    _, done = post(MANAGER, f"/actions/{draft['action_id']}/approve", {})
    return int(done["ticket_id"])


def state(conn: psycopg.Connection) -> object:
    return conn.execute("SELECT category, priority, status FROM tickets").fetchone()


def test_ticket_changes_only_after_the_manager_approves(
    post: Post, conn: psycopg.Connection, ticket: int
) -> None:
    code, draft = post(MANAGER, f"/tickets/{ticket}/change", {"priority": "high"})
    assert (code, draft["status"]) == (200, "pending")
    assert draft["draft"]["before"]["priority"] == "medium"
    assert state(conn) == ("plumbing", "medium", "open")
    code, done = post(MANAGER, f"/actions/{draft['action_id']}/approve", {})
    assert (code, done["ticket_id"]) == (200, ticket)
    assert state(conn) == ("plumbing", "high", "open")


def test_resident_cannot_ask_for_a_change_and_it_is_logged(
    post: Post, conn: psycopg.Connection, ticket: int
) -> None:
    code, _ = post(RESIDENT, f"/tickets/{ticket}/change", {"priority": "high"})
    assert code == 403
    row = conn.execute(
        "SELECT event, actor_id, tool, reason FROM audit_log ORDER BY id DESC"
    ).fetchone()
    assert row == ("denied", "R0495", "change_ticket", "role_not_allowed")


def test_a_ticket_that_changed_meanwhile_gives_a_conflict(
    post: Post, conn: psycopg.Connection, ticket: int
) -> None:
    path = f"/tickets/{ticket}/change"
    drafts = [post(MANAGER, path, {"status": s})[1] for s in ("in_progress", "closed")]
    codes = [post(MANAGER, f"/actions/{d['action_id']}/approve", {})[0] for d in drafts]
    assert codes == [200, 409]
    assert state(conn) == ("plumbing", "medium", "in_progress")


@pytest.mark.parametrize(
    ("path", "body", "code"),
    [
        ("/tickets/999/change", {"status": "closed"}, 404),
        ("/tickets/T0001/change", {"status": "closed"}, 422),
        ("/tickets/1/change", {"status": "open"}, 422),
        ("/tickets/1/change", {}, 422),
        ("/tickets/1/change", {"status": "approved"}, 422),
        ("/tickets/1/change", {"summary": "x"}, 422),
    ],
)
def test_a_request_that_makes_no_sense_saves_nothing(
    post: Post,
    conn: psycopg.Connection,
    ticket: int,
    path: str,
    body: dict[str, str],
    code: int,
) -> None:
    assert ticket == 1
    assert post(MANAGER, path, body)[0] == code
    assert count(conn, "pending_actions") == 1


def test_the_property_api_shows_the_closing_date(
    post: Post, ticket: int, office_url: str
) -> None:
    _, draft = post(MANAGER, f"/tickets/{ticket}/change", {"status": "closed"})
    post(MANAGER, f"/actions/{draft['action_id']}/approve", {})
    reply = httpx2.get(
        f"{office_url}/units/CEM/B-03-04/tickets", headers={"X-API-Key": KEY}
    )
    mine = [t for t in reply.json() if t["source"] == "agent"]
    zone = datetime.timezone(datetime.timedelta(hours=8))
    today = datetime.datetime.now(zone).date().isoformat()
    assert [(t["status"], t["closed_on"]) for t in mine] == [("closed", today)]


@pytest.mark.parametrize(
    ("user", "units", "failed"),
    [(MANAGER, [], False), (RESIDENT, ["CEM/B-03-04"], True)],
)
def test_calling_the_tool_directly_changes_nothing(
    conn: psycopg.Connection,
    mcp_url: str,
    ticket: int,
    user: Any,
    units: list[str],
    failed: bool,
) -> None:
    asked = {
        "action": "triage",
        "building": "CEM",
        "unit_id": "B-03-04",
        "ticket_id": str(ticket),
        "status": "closed",
    }
    token = make_mcp_token(user, units, SECRET)
    _, refused = asyncio.run(call_tool(mcp_url, token, TOOL, asked))
    assert refused is failed
    assert state(conn) == ("plumbing", "medium", "open")
    assert count(conn, "pending_actions") == 1
