from pathlib import Path

import psycopg

from agent import store


def users(conn: psycopg.Connection) -> list[tuple[str, str]]:
    return conn.execute("SELECT user_id, role FROM users ORDER BY user_id").fetchall()


def test_users_are_one_manager_and_the_residents(conn: psycopg.Connection) -> None:
    assert users(conn) == [("MGR01", "manager"), ("R0001", "resident")]


def test_resident_file_cannot_make_a_manager(
    conn: psycopg.Connection, tmp_path: Path
) -> None:
    residents = tmp_path / "more.csv"
    residents.write_text("resident_id,role\nR0002,manager\nMGR01,owner\n")
    store.load_users(conn, residents)
    assert users(conn) == [("MGR01", "manager"), ("R0002", "resident")]


def test_setup_can_run_again_without_losing_anything(
    conn: psycopg.Connection, action: str
) -> None:
    store.create_tables(conn)
    assert store.get_action(conn, action).status == "pending"
