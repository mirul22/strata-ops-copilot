import psycopg
import pytest

from agent.actions import save_pending
from agent.models import TicketPayload


@pytest.fixture
def payload() -> TicketPayload:
    return TicketPayload(
        message_id="M02",
        building="CEM",
        unit_id="B-14-03",
        resident_id="R0001",
        category="plumbing",
        priority="high",
        summary="Kitchen pipe is leaking badly",
    )


@pytest.fixture
def action(conn: psycopg.Connection, payload: TicketPayload) -> str:
    return save_pending(conn, payload, "paip dapur bocor teruk")
