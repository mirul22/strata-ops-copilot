import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from agent.audit import verify
from agent.mock import MockDrafter
from agent.runs import RUN_LOCK
from agent.store import get_action
from ingest.models import MessageEntry
from rag.llm import Completion
from rag.redact import IC, PHONE
from services.api.app import create_app

Login = Callable[[str, str], dict[str, str]]
RunTogether = Callable[..., list[object]]
# M02 is a leaking kitchen pipe, sent by R0558.
SENDER = ("R0558", "resident")
OTHER = ("R0001", "resident")


@pytest.fixture
def boss(client: TestClient, login: Login) -> dict[str, str]:
    return login("MGR01", "manager")


def draft(client: TestClient, headers: dict[str, str], message: str = "M02") -> str:
    reply = client.post(f"/messages/{message}/draft", headers=headers)
    assert reply.status_code == 200, reply.text
    return str(reply.json()["action_id"])


def events(conn: psycopg.Connection) -> list[str]:
    assert verify(conn).problem is None
    rows = conn.execute("SELECT event FROM audit_log ORDER BY id").fetchall()
    return [row[0] for row in rows]


def tickets(conn: psycopg.Connection) -> int:
    row = conn.execute("SELECT count(*) FROM tickets").fetchone()
    assert row
    return int(row[0])


def test_draft_waits_for_the_manager(
    client: TestClient, conn: psycopg.Connection, boss: dict[str, str]
) -> None:
    reply = client.post("/messages/M02/draft", headers=boss).json()
    assert (reply["decision"], reply["status"]) == ("ticket", "pending")
    assert reply["draft"]["unit_id"] == "B-14-03"
    assert (events(conn), tickets(conn)) == (["requested"], 0)


def test_resident_can_draft_from_their_own_message(
    client: TestClient, login: Login, conn: psycopg.Connection
) -> None:
    draft(client, login(*SENDER))
    assert events(conn) == ["requested"]


def test_someone_elses_message_looks_missing_and_is_logged(
    client: TestClient, login: Login, conn: psycopg.Connection
) -> None:
    conn.execute(
        "INSERT INTO users VALUES ('R0001', 'resident') ON CONFLICT DO NOTHING"
    )
    other = client.post("/messages/M02/draft", headers=login(*OTHER))
    missing = client.post("/messages/M99/draft", headers=login(*OTHER))
    assert (other.status_code, other.json()) == (404, missing.json())
    row = conn.execute("SELECT event, actor_id, reason FROM audit_log").fetchall()
    assert row == [("denied", "R0001", "not_own_message")]


def test_question_gets_no_action(
    client: TestClient, conn: psycopg.Connection, boss: dict[str, str]
) -> None:
    reply = client.post("/messages/M14/draft", headers=boss).json()
    assert (reply["decision"], reply["action_id"]) == ("no_ticket", None)
    assert events(conn) == ["no_ticket"]


def test_office_message_cannot_be_drafted(
    client: TestClient, conn: psycopg.Connection, boss: dict[str, str]
) -> None:
    assert client.post("/messages/M05/draft", headers=boss).status_code == 409
    assert events(conn) == []


def test_list_shows_the_residents_own_words(
    client: TestClient, boss: dict[str, str]
) -> None:
    action = draft(client, boss)
    (item,) = client.get("/actions", headers=boss).json()
    assert (item["action_id"], item["status"]) == (action, "pending")
    assert "please send a plumber today" in item["message"]
    assert "[IC]" in item["message"]


def test_changed_message_is_not_shown_as_the_source(
    client: TestClient, boss: dict[str, str], out_dir: Path, tmp_path: Path
) -> None:
    draft(client, boss)
    text = (out_dir / "messages.jsonl").read_text(encoding="utf-8")
    changed = tmp_path / "messages.jsonl"
    changed.write_text(text.replace("bocor teruk", "ok"), encoding="utf-8")
    (item,) = TestClient(create_app(changed)).get("/actions", headers=boss).json()
    assert item["message"] is None


def test_approve_creates_the_ticket(
    client: TestClient, conn: psycopg.Connection, boss: dict[str, str]
) -> None:
    action = draft(client, boss)
    reply = client.post(f"/actions/{action}/approve", headers=boss).json()
    row = conn.execute("SELECT ticket_id, action_id FROM tickets").fetchone()
    assert row == (reply["ticket_id"], action)
    assert reply["status"] == "applied"
    assert events(conn) == ["requested", "approved", "applied"]
    assert client.get("/actions", headers=boss).json() == []


def test_reject_keeps_the_reason_and_creates_nothing(
    client: TestClient, conn: psycopg.Connection, boss: dict[str, str]
) -> None:
    action = draft(client, boss)
    body = {"reason": "duplicate"}
    reply = client.post(f"/actions/{action}/reject", json=body, headers=boss).json()
    assert (reply["status"], reply["ticket_id"]) == ("rejected", None)
    rows = conn.execute("SELECT event, reason FROM audit_log ORDER BY id").fetchall()
    assert rows[-1] == ("rejected", "duplicate")
    assert tickets(conn) == 0


def test_opposite_decision_is_refused(client: TestClient, boss: dict[str, str]) -> None:
    action = draft(client, boss)
    client.post(f"/actions/{action}/approve", headers=boss)
    body = {"reason": "changed my mind"}
    reply = client.post(f"/actions/{action}/reject", json=body, headers=boss)
    assert reply.status_code == 409


@pytest.mark.parametrize("path", ["approve", "reject"])
def test_resident_cannot_decide_and_the_try_is_logged(
    client: TestClient,
    login: Login,
    conn: psycopg.Connection,
    boss: dict[str, str],
    path: str,
) -> None:
    action = draft(client, boss)
    reply = client.post(
        f"/actions/{action}/{path}", json={"reason": "x"}, headers=login(*SENDER)
    )
    assert reply.status_code == 403
    assert events(conn) == ["requested", "denied"]
    assert get_action(conn, action).status == "pending"
    assert tickets(conn) == 0


def test_resident_cannot_list_drafts(client: TestClient, login: Login) -> None:
    assert client.get("/actions", headers=login(*SENDER)).status_code == 403


def test_every_request_needs_a_token(client: TestClient) -> None:
    paths = [
        ("POST", "/messages/M02/draft"),
        ("GET", "/actions"),
        ("POST", "/actions/0123456789abcdef/approve"),
        ("POST", "/actions/0123456789abcdef/reject"),
        ("GET", "/messages/open"),
        ("POST", "/messages/M14/handled"),
    ]
    codes = [
        client.request(method, path, json={"reason": "x"}).status_code
        for method, path in paths
    ]
    assert codes == [401] * 6


def test_request_cannot_name_the_user(client: TestClient, boss: dict[str, str]) -> None:
    action = draft(client, boss)
    body = {"reason": "x", "user_id": "MGR01"}
    reply = client.post(f"/actions/{action}/reject", json=body, headers=boss)
    assert reply.status_code == 422


@pytest.mark.parametrize("action", ["0123456789abcdef", "nope", "%00"])
def test_unknown_action_is_refused(
    client: TestClient, boss: dict[str, str], action: str
) -> None:
    reply = client.post(f"/actions/{action}/approve", headers=boss)
    assert reply.status_code in (404, 422)


def test_approving_twice_gives_the_same_ticket(
    client: TestClient, conn: psycopg.Connection, boss: dict[str, str]
) -> None:
    action = draft(client, boss)
    first = client.post(f"/actions/{action}/approve", headers=boss)
    second = client.post(f"/actions/{action}/approve", headers=boss)
    assert first.json() == second.json()
    assert tickets(conn) == 1


def test_approving_at_the_same_moment_gives_one_ticket(
    client: TestClient,
    conn: psycopg.Connection,
    boss: dict[str, str],
    run_together: RunTogether,
) -> None:
    action = draft(client, boss)

    def approve(_: psycopg.Connection) -> Response:
        return client.post(f"/actions/{action}/approve", headers=boss)

    replies = run_together(lambda c: get_action(c, action, lock=True), approve, approve)
    assert [r.status_code for r in replies if isinstance(r, Response)] == [200, 200]
    assert events(conn) == ["requested", "approved", "applied"]
    assert tickets(conn) == 1


def test_drafting_at_the_same_moment_calls_the_model_once(
    client: TestClient,
    conn: psycopg.Connection,
    boss: dict[str, str],
    run_together: RunTogether,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    original = MockDrafter.fill_form

    def keep(self: MockDrafter, system: str, user: str, *rest: Any) -> Completion:
        calls.append(user)
        return original(self, system, user, *rest)

    monkeypatch.setattr(MockDrafter, "fill_form", keep)
    action = draft(client, boss)
    conn.execute("DELETE FROM checkpoints")
    conn.execute("DELETE FROM pending_actions")
    calls.clear()

    def again(_: psycopg.Connection) -> Response:
        return client.post("/messages/M02/draft", headers=boss)

    replies = run_together(
        lambda c: c.execute(
            "SELECT pg_advisory_xact_lock(%s, hashtext(%s))", (RUN_LOCK, action)
        ),
        again,
        again,
    )
    assert [r.status_code for r in replies if isinstance(r, Response)] == [200, 200]
    assert len(calls) == 1


def test_bad_model_reply_is_reported(
    client: TestClient, boss: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        MockDrafter, "fill_form", lambda *args: Completion("not json", 1, 1, 1)
    )
    reply = client.post("/messages/M02/draft", headers=boss)
    assert (reply.status_code, reply.json()) == (
        502,
        {"detail": "The model gave no valid draft"},
    )


def test_model_error_on_a_draft_is_reported_without_its_text(
    client: TestClient,
    boss: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail(*args: object) -> Completion:
        raise RuntimeError("OpenAI returned 401: key sk-abc")

    monkeypatch.setattr(MockDrafter, "fill_form", fail)
    reply = client.post("/messages/M02/draft", headers=boss)
    assert reply.status_code == 502
    assert "sk-abc" not in reply.text + caplog.text


def test_no_ic_phone_or_token_in_replies_or_logs(
    client: TestClient,
    out_dir: Path,
    boss: dict[str, str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    lines = (out_dir / "messages.jsonl").read_text(encoding="utf-8").splitlines()
    text = ""
    for line in lines:
        message = MessageEntry.model_validate_json(line).message_id
        text += client.post(f"/messages/{message}/draft", headers=boss).text
    listed = client.get("/actions", headers=boss)
    text += listed.text
    for item in listed.json():
        path = f"/actions/{item['action_id']}/approve"
        text += client.post(path, headers=boss).text
    raw = (out_dir.parent / "data" / "messages.jsonl").read_text(encoding="utf-8")
    numbers = {m.group() for p in (IC, PHONE) for m in p.finditer(raw)}
    assert len(numbers) == 12
    assert len(listed.json()) == 9
    text += caplog.text
    secrets = [*numbers, boss["Authorization"].removeprefix("Bearer ")]
    assert [s for s in secrets if s in text or s in json.loads(json.dumps(text))] == []


def test_open_list_and_marking_a_message(
    client: TestClient, conn: psycopg.Connection, boss: dict[str, str]
) -> None:
    client.post("/messages/M14/draft", headers=boss)
    listed = client.get("/messages/open", headers=boss).json()
    (item,) = [m for m in listed if m["message_id"] == "M14"]
    assert (item["why"], item["reason"]) == ("no_ticket", "no fault found")
    reply = client.post("/messages/M14/handled", json={"note": "called"}, headers=boss)
    assert (reply.status_code, reply.json()) == (200, {"message_id": "M14"})
    after = client.get("/messages/open", headers=boss).json()
    assert len(after) == len(listed) - 1
    assert events(conn) == ["no_ticket", "handled"]


def test_note_is_optional(client: TestClient, boss: dict[str, str]) -> None:
    assert client.post("/messages/M14/handled", headers=boss).status_code == 200


def test_resident_cannot_see_the_open_list_or_mark_a_message(
    client: TestClient, login: Login, conn: psycopg.Connection
) -> None:
    headers = login(*SENDER)
    assert client.get("/messages/open", headers=headers).status_code == 403
    assert client.post("/messages/M14/handled", headers=headers).status_code == 403
    assert events(conn) == ["denied"]


def test_message_with_a_draft_cannot_be_marked(
    client: TestClient, boss: dict[str, str]
) -> None:
    draft(client, boss)
    assert client.post("/messages/M02/handled", headers=boss).status_code == 409


def test_missing_table_says_to_run_setup(
    client: TestClient, conn: psycopg.Connection, boss: dict[str, str]
) -> None:
    conn.execute("DROP TABLE handled_messages")
    reply = client.get("/messages/open", headers=boss)
    assert reply.status_code == 503
    assert "python -m agent setup" in reply.json()["detail"]
