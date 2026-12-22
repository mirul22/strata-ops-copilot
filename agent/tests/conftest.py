import threading
from collections.abc import Callable
from pathlib import Path

import psycopg
import pytest

from agent.__main__ import main
from agent.actions import save_pending
from agent.models import TicketPayload
from data.generate.__main__ import main as generate
from ingest.__main__ import main as ingest

WAITING = """
SELECT count(*) FROM pg_stat_activity
WHERE datname = current_database() AND wait_event_type = 'Lock'
"""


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


@pytest.fixture
def run_together(url: str) -> Callable[..., list[object]]:
    """Runs each job on its own connection while `blocker` holds a lock, and frees
    them only once all are waiting, so they really do overlap."""

    def run(
        blocker: Callable[[psycopg.Connection], object],
        *jobs: Callable[[psycopg.Connection], object],
    ) -> list[object]:
        results: list[object] = []

        def work(job: Callable[[psycopg.Connection], object]) -> None:
            with psycopg.connect(url, autocommit=True) as own:
                try:
                    results.append(job(own))
                except Exception as error:
                    results.append(error)

        threads = [threading.Thread(target=work, args=(job,)) for job in jobs]
        with (
            psycopg.connect(url, autocommit=True) as watcher,
            psycopg.connect(url, autocommit=True) as holder,
            holder.transaction(),
        ):
            blocker(holder)
            for thread in threads:
                thread.start()
            wait_until_blocked(watcher, len(jobs))
        for thread in threads:
            thread.join(timeout=10)
        return results

    return run


def wait_until_blocked(conn: psycopg.Connection, expected: int) -> None:
    pause = threading.Event()
    for _ in range(200):
        row = conn.execute(WAITING).fetchone()
        if row and row[0] == expected:
            return
        pause.wait(0.05)
    raise AssertionError(f"{expected} connections never waited for the lock")


@pytest.fixture(scope="session")
def messages(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The cleaned messages, made from the seeds the way `python -m ingest` does."""
    base = tmp_path_factory.mktemp("agent")
    generate(base / "data")
    ingest(base / "data", base / "ingest")
    return base / "ingest" / "messages.jsonl"


@pytest.fixture
def out_dir(
    conn: psycopg.Connection, url: str, messages: Path, monkeypatch: pytest.MonkeyPatch
) -> Path:
    """Sets the commands up on the test database, always with the mock model."""
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    main(["setup"], messages.parent)
    return messages.parent
