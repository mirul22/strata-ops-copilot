import psycopg
import pytest
from pydantic import ValidationError

from agent import store
from agent.__main__ import main
from agent.actions import NotAllowed, apply, decide
from agent.models import TicketPayload
from agent.requests import save_request
from agent.tests.test_actions import status
from ingest.__main__ import OUT_DIR


@pytest.fixture
def asked() -> TicketPayload:
    return TicketPayload(
        message_id=None,
        building="CEM",
        unit_id="B-03-04",
        resident_id=None,
        category="plumbing",
        priority="medium",
        summary="The kitchen tap leaks.",
    )


@pytest.fixture
def action(conn: psycopg.Connection, asked: TicketPayload) -> str:
    return save_request(conn, asked, "MGR01", "manager")


@pytest.fixture
def command(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("LLM_PROVIDER", "mock")


@pytest.mark.usefixtures("command")
def test_pending_command_says_who_asked(
    action: str, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["pending"])
    out = capsys.readouterr().out
    assert action in out
    assert "Asked for by MGR01, without a message." in out


@pytest.mark.usefixtures("command")
def test_approve_command_creates_the_ticket(
    action: str, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["approve", action, "--as", "MGR01"], OUT_DIR)
    assert "ticket 1" in capsys.readouterr().out


@pytest.mark.usefixtures("command")
def test_approving_again_finishes_after_a_crash(
    conn: psycopg.Connection, action: str
) -> None:
    decide(conn, action, "MGR01", "approved")
    main(["approve", action, "--as", "MGR01"], OUT_DIR)
    assert status(conn, action) == "applied"


def test_resident_cannot_approve_a_request(
    conn: psycopg.Connection, action: str
) -> None:
    with pytest.raises(NotAllowed):
        decide(conn, action, "R0001", "approved")
    assert status(conn, action) == "pending"


def test_setup_lets_an_older_table_hold_a_ticket_without_a_resident(
    conn: psycopg.Connection, action: str
) -> None:
    conn.execute("ALTER TABLE tickets ALTER COLUMN resident_id SET NOT NULL")
    store.create_tables(conn)
    decide(conn, action, "MGR01", "approved")
    assert apply(conn, action) == 1


@pytest.mark.parametrize("summary", ["\u200b", "x" * 301])
def test_summary_length_is_checked_after_cleaning(
    asked: TicketPayload, summary: str
) -> None:
    with pytest.raises(ValidationError, match="1 to 300 characters"):
        TicketPayload.model_validate(asked.model_dump() | {"summary": summary})
