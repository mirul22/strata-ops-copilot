"""Shared by the agent and API tests, which both need a real database."""

import os
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from dotenv import dotenv_values

from agent import store


@pytest.fixture(scope="session")
def url() -> str:
    """A database next to the real one, with _test after its name, because these
    tests drop tables."""
    # Only this one value is read, so an API key in .env never reaches a test.
    name = "DATABASE_URL"
    real = os.environ.get(name) or dotenv_values(".env").get(name)
    if not real:
        pytest.skip(f"{name} is not set")
    try:
        return store.side_database(real, "_test")
    except psycopg.OperationalError as error:
        # One message instead of the same error for every test.
        pytest.exit(f"Cannot use the database. Is Docker running?\n{error}", 1)
    except psycopg.ProgrammingError:
        # The error can quote part of the password, so it is left out.
        pytest.exit(f"{name} is not a valid address", 1)


@pytest.fixture
def conn(url: str, tmp_path: Path) -> Iterator[psycopg.Connection]:
    residents = tmp_path / "residents.csv"
    residents.write_text("resident_id,role,name\nR0001,owner,Test Resident\n")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(
            "DROP TABLE IF EXISTS audit_log, tickets, pending_actions, users,"
            " checkpoints, checkpoint_blobs, checkpoint_writes, checkpoint_migrations"
            " CASCADE"
        )
        store.create_tables(conn)
        store.load_users(conn, residents)
        yield conn
