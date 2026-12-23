import csv
import re
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from agent.actions import apply, decide, save_pending
from agent.models import TicketPayload
from rag.redact import redact
from services.pms.app import create_app
from services.pms.tests.conftest import KEY

UNIT = "/units/MER/B-11-07"


@pytest.fixture
def database(
    conn: psycopg.Connection, url: str, monkeypatch: pytest.MonkeyPatch
) -> psycopg.Connection:
    monkeypatch.setenv("DATABASE_URL", url)
    return conn


def save_ticket(conn: psycopg.Connection, *, approve: bool) -> None:
    payload = TicketPayload(
        message_id="M01",
        building="MER",
        unit_id="B-11-07",
        resident_id="R0001",
        category="plumbing",
        priority="high",
        summary="Water is leaking under the sink.",
    )
    action_id = save_pending(conn, payload, "The sink leaks.")
    if approve:
        decide(conn, action_id, "MGR01", "approved")
        apply(conn, action_id)


def test_arrears_come_with_every_doubt(client: TestClient) -> None:
    reply = client.get(f"{UNIT}/arrears")
    assert reply.status_code == 200
    assert set(reply.json()) == {
        "building",
        "unit_id",
        "balance",
        "last_entry",
        "left_out",
        "left_out_rows_of_unknown_units",
        "possible_duplicates",
    }


def test_money_is_sent_as_text_with_two_decimals(client: TestClient) -> None:
    balance = client.get(f"{UNIT}/arrears").json()["balance"]
    assert re.fullmatch(r"-?\d+\.\d\d", balance)


def test_arrears_do_not_need_the_database(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://127.0.0.1:1/none")
    assert client.get(f"{UNIT}/arrears").status_code == 200


WRONG_KEYS: dict[str, dict[bytes, bytes]] = {
    "none": {},
    "empty": {b"X-API-Key": b""},
    "one letter short": {b"X-API-Key": KEY[:-1].encode()},
    "other case": {b"X-API-Key": KEY.swapcase().encode()},
    "not plain text": {b"X-API-Key": "k\u00e9y".encode()},
}


@pytest.mark.parametrize("what", ["arrears", "tickets"])
@pytest.mark.parametrize("wrong", WRONG_KEYS)
def test_wrong_key_is_refused(stranger: TestClient, wrong: str, what: str) -> None:
    reply = stranger.get(f"{UNIT}/{what}", headers=WRONG_KEYS[wrong])
    assert reply.status_code == 401


def test_wrong_key_does_not_learn_which_units_exist(stranger: TestClient) -> None:
    assert stranger.get("/units/MER/Z-99-99/arrears").status_code == 401


def test_wrong_key_opens_no_database_connection(
    stranger: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("services.api.auth.connect", lambda: pytest.fail("connected"))
    assert stranger.get(f"{UNIT}/tickets").status_code == 401


def test_wrong_key_is_not_logged(
    stranger: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    stranger.get(f"{UNIT}/arrears", headers={"X-API-Key": KEY[:-1]})
    assert "key refused" in caplog.text
    assert KEY[:-1] not in caplog.text


@pytest.mark.parametrize("key", [None, "", "short"])
def test_service_does_not_start_without_a_long_key(
    files: Path, monkeypatch: pytest.MonkeyPatch, key: str | None
) -> None:
    monkeypatch.delenv("PMS_API_KEY", raising=False)
    if key is not None:
        monkeypatch.setenv("PMS_API_KEY", key)
    with pytest.raises(SystemExit, match="PMS_API_KEY"):
        create_app(files)


@pytest.mark.parametrize("path", ["MER/Z-99-99", "XXX/B-11-07", "CEM/B-99-07"])
@pytest.mark.parametrize("what", ["arrears", "tickets"])
def test_unknown_unit_is_not_found(
    client: TestClient, database: psycopg.Connection, path: str, what: str
) -> None:
    reply = client.get(f"/units/{path}/{what}")
    assert (reply.status_code, reply.json()) == (404, {"detail": "No such unit"})


def test_tickets_hold_the_old_ones_and_the_approved_one(
    client: TestClient, database: psycopg.Connection
) -> None:
    save_ticket(database, approve=True)
    tickets = client.get(f"{UNIT}/tickets").json()
    assert [(t["source"], t["category"]) for t in tickets] == [
        ("agent", "plumbing"),
        ("office", "lift"),
    ]


def test_draft_waiting_for_approval_is_not_a_ticket(
    client: TestClient, database: psycopg.Connection
) -> None:
    save_ticket(database, approve=False)
    sources = [t["source"] for t in client.get(f"{UNIT}/tickets").json()]
    assert sources == ["office"]


def test_ticket_of_another_unit_is_not_shown(
    client: TestClient, database: psycopg.Connection
) -> None:
    save_ticket(database, approve=True)
    tickets = client.get("/units/CEM/A-01-01/tickets").json()
    assert "agent" not in [t["source"] for t in tickets]


def test_ticket_opened_after_midnight_has_the_local_date(
    client: TestClient, database: psycopg.Connection
) -> None:
    save_ticket(database, approve=True)
    database.execute("UPDATE tickets SET opened_at = '2026-12-22 17:30+00'")
    ticket = client.get(f"{UNIT}/tickets").json()[0]
    assert ticket["opened_on"] == "2026-12-23"


def test_tickets_before_agent_setup_say_what_to_run(
    client: TestClient, database: psycopg.Connection
) -> None:
    database.execute("DROP TABLE tickets")
    reply = client.get(f"{UNIT}/tickets")
    assert reply.status_code == 503
    assert "python -m agent setup" in reply.text


def test_no_reply_holds_a_name_ic_or_phone(
    client: TestClient, database: psycopg.Connection, files: Path
) -> None:
    with (files / "residents.csv").open(newline="", encoding="utf-8") as file:
        residents = list(csv.DictReader(file))
    private = {r[field] for r in residents for field in ("name", "ic_number", "phone")}
    with (files / "units.csv").open(newline="", encoding="utf-8") as file:
        units = [(u["building"], u["unit_id"]) for u in csv.DictReader(file)]
    replies = "\n".join(
        client.get(f"/units/{building}/{unit}/{what}").text
        for building, unit in units
        for what in ("arrears", "tickets")
    )
    assert [text for text in private if text and text in replies] == []
    assert redact(replies) == replies


def test_service_has_no_request_that_changes_anything(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert {method for path in paths.values() for method in path} == {"get"}
