from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row

from agent import audit
from agent.models import Action
from ingest.csv_io import read_rows

STAFF_CSV = Path(__file__).parents[1] / "data" / "seeds" / "staff.csv"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id text PRIMARY KEY,
    role text NOT NULL CHECK (role IN ('manager', 'resident'))
);
CREATE TABLE IF NOT EXISTS pending_actions (
    action_id text PRIMARY KEY,
    payload jsonb NOT NULL,
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'applied', 'rejected')),
    decided_by text,
    created_at timestamptz NOT NULL DEFAULT now(),
    decided_at timestamptz
);
CREATE TABLE IF NOT EXISTS tickets (
    ticket_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    action_id text NOT NULL UNIQUE REFERENCES pending_actions,
    building text NOT NULL,
    unit_id text NOT NULL,
    resident_id text,
    category text NOT NULL,
    priority text NOT NULL,
    summary text NOT NULL,
    status text NOT NULL DEFAULT 'open',
    opened_at timestamptz NOT NULL DEFAULT now(),
    closed_at timestamptz
);
-- For a table made before tickets could come without a resident, or be closed.
ALTER TABLE tickets ALTER COLUMN resident_id DROP NOT NULL;
ALTER TABLE tickets ADD COLUMN IF NOT EXISTS closed_at timestamptz;
CREATE TABLE IF NOT EXISTS handled_messages (
    action_id text PRIMARY KEY,
    message_id text NOT NULL,
    handled_by text NOT NULL,
    note text NOT NULL,
    handled_at timestamptz NOT NULL DEFAULT now()
);
"""


class UnknownAction(Exception):
    pass


def side_database(real_url: str, suffix: str, *, fresh: bool = False) -> str:
    """A second database for tests and evals, named after the real one, so they never
    write to it. With `fresh` it starts empty."""
    with psycopg.connect(real_url, autocommit=True) as conn:
        name = conn.info.dbname.removesuffix(suffix) + suffix
        if fresh:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(name))
            )
        query = "SELECT 1 FROM pg_database WHERE datname = %s"
        if conn.execute(query, (name,)).fetchone() is None:
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    return make_conninfo(real_url, dbname=name)


def create_tables(conn: psycopg.Connection) -> None:
    with conn.transaction():
        conn.execute(SCHEMA)
        conn.execute(audit.SCHEMA)


def load_users(
    conn: psycopg.Connection, residents_csv: Path, staff_csv: Path = STAFF_CSV
) -> None:
    """Replace the user list. Only the resident ids are read, and everyone in that
    file is a resident whatever its own role column says."""
    staff = [(row["user_id"], row["role"]) for row in read_rows(staff_csv)]
    residents = [(row["resident_id"], "resident") for row in read_rows(residents_csv)]
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("DELETE FROM users")
        cur.executemany(
            "INSERT INTO users VALUES (%s, %s) ON CONFLICT DO NOTHING",
            staff + residents,
        )


def role_of(conn: psycopg.Connection, user_id: str) -> str | None:
    row = conn.execute(
        "SELECT role FROM users WHERE user_id = %s", (user_id,)
    ).fetchone()
    return row[0] if row else None


def open_actions(conn: psycopg.Connection) -> list[Action]:
    """Waiting for the manager, or approved with no ticket yet. High priority and
    then the oldest first."""
    query = """
        SELECT action_id, payload, status, decided_by
        FROM pending_actions WHERE status IN ('pending', 'approved')
        ORDER BY array_position(ARRAY['high', 'medium', 'low'],
            coalesce(payload->>'priority', payload->'after'->>'priority')), created_at
    """
    with conn.cursor(row_factory=dict_row) as cur:
        return [Action.model_validate(row) for row in cur.execute(query)]


def get_action(
    conn: psycopg.Connection, action_id: str, *, lock: bool = False
) -> Action:
    """With `lock`, others who want this action wait until the transaction ends."""
    query = """
        SELECT action_id, payload, status, decided_by
        FROM pending_actions WHERE action_id = %s
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(query + ("FOR UPDATE" if lock else ""), (action_id,))
        row = cur.fetchone()
    if row is None:
        raise UnknownAction(action_id)
    return Action.model_validate(row)
