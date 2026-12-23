"""The API, the MCP server and the property API, all real, on one database."""

import asyncio
import secrets
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from services.api.app import create_app
from services.api.office_tools import call_tool
from services.api.tokens import User, make_mcp_token, make_token
from services.tests.conftest import SECRET

API_SECRET = secrets.token_urlsafe(32)
MANAGER = User(user_id="MGR01", role="manager")
RESIDENT = User(user_id="R0495", role="resident")
ASKED = {
    "building": "CEM",
    "unit_id": "B-03-04",
    "category": "plumbing",
    "priority": "medium",
    "summary": "The kitchen tap leaks.",
}
Post = Callable[[User, str, dict[str, str]], tuple[int, dict[str, Any]]]


@pytest.fixture
def post(out_dir: Path, mcp_url: str, monkeypatch: pytest.MonkeyPatch) -> Post:
    monkeypatch.setenv("API_TOKEN_SECRET", API_SECRET)
    monkeypatch.setenv("MCP_TOKEN_SECRET", SECRET)
    monkeypatch.setenv("MCP_URL", mcp_url)
    client = TestClient(
        create_app(out_dir / "messages.jsonl", out_dir / "residents.csv")
    )

    def send(user: User, path: str, body: dict[str, str]) -> tuple[int, dict[str, Any]]:
        headers = {"Authorization": f"Bearer {make_token(user, API_SECRET)}"}
        reply = client.post(path, json=body, headers=headers)
        return reply.status_code, reply.json()

    return send


def count(conn: psycopg.Connection, table: str) -> int:
    row = conn.execute(f"SELECT count(*) FROM {table}".encode()).fetchone()
    assert row
    return int(row[0])


@pytest.mark.parametrize("user", [MANAGER, RESIDENT])
def test_ticket_exists_only_after_the_manager_approves(
    post: Post, conn: psycopg.Connection, user: User
) -> None:
    status, draft = post(user, "/tickets", ASKED)
    assert (status, draft["status"]) == (200, "pending")
    assert count(conn, "tickets") == 0
    status, done = post(MANAGER, f"/actions/{draft['action_id']}/approve", {})
    assert (status, done["status"]) == (200, "applied")
    assert count(conn, "tickets") == 1


def test_resident_is_refused_a_neighbours_unit_and_it_is_logged(
    post: Post, conn: psycopg.Connection
) -> None:
    status, _ = post(RESIDENT, "/tickets", ASKED | {"unit_id": "B-03-05"})
    assert status == 403
    rows = conn.execute("SELECT event, actor_id, reason FROM audit_log").fetchall()
    assert rows == [("denied", "R0495", "not_own_unit")]


def test_manager_is_told_that_a_unit_does_not_exist(post: Post) -> None:
    status, _ = post(MANAGER, "/tickets", ASKED | {"unit_id": "Z-99-99"})
    assert status == 404


def test_malay_words_and_symbols_arrive_unchanged(post: Post) -> None:
    summary = 'Paip dapur "bocor" – 水漏れ 😅'
    status, draft = post(MANAGER, "/tickets", ASKED | {"summary": summary})
    assert status == 200
    assert draft["draft"]["summary"] == summary


def test_calling_the_tool_directly_saves_nothing(
    conn: psycopg.Connection, mcp_url: str
) -> None:
    asked = {"action": "create"} | ASKED
    token = make_mcp_token(MANAGER, [], SECRET)
    call = call_tool(mcp_url, token, "create_or_triage_ticket", asked)
    assert asyncio.run(call) == (asked, False)
    assert (count(conn, "pending_actions"), count(conn, "tickets")) == (0, 0)
