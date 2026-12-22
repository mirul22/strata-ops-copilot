import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

from agent.__main__ import main
from agent.audit import verify
from agent.tests.crash import DIED

ROOT = Path(__file__).parents[2]


def start(moment: str, out_dir: Path, *command: str) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, "-m", "agent.tests.crash", moment, str(out_dir), *command],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        text=True,
    )


def die(moment: str, out_dir: Path, *command: str) -> None:
    process = start(moment, out_dir, *command)
    process.communicate(timeout=60)
    assert process.returncode == DIED


def saved_action(conn: psycopg.Connection) -> str:
    row = conn.execute("SELECT action_id FROM pending_actions").fetchone()
    assert row
    return str(row[0])


def assert_one_ticket(conn: psycopg.Connection) -> None:
    assert conn.execute("SELECT count(*) FROM tickets").fetchone() == (1,)
    assert conn.execute("SELECT status FROM pending_actions").fetchall() == [
        ("applied",)
    ]
    rows = conn.execute("SELECT event FROM audit_log ORDER BY id").fetchall()
    assert [row[0] for row in rows] == ["requested", "approved", "applied"]
    assert verify(conn).problem is None


def test_killed_while_waiting_then_approved(
    conn: psycopg.Connection, out_dir: Path
) -> None:
    process = start("while waiting", out_dir, "draft", "M02")
    assert process.stdout and process.stdout.readline().strip() == "waiting"
    process.kill()
    process.communicate(timeout=60)
    main(["approve", saved_action(conn), "--as", "MGR01"], out_dir)
    assert_one_ticket(conn)


@pytest.mark.parametrize("moment", ["after drafting", "after saving the action"])
def test_killed_while_drafting_then_run_again(
    conn: psycopg.Connection, out_dir: Path, moment: str
) -> None:
    die(moment, out_dir, "draft", "M02")
    main(["draft", "M02"], out_dir)
    main(["approve", saved_action(conn), "--as", "MGR01"], out_dir)
    assert_one_ticket(conn)


def test_killed_after_saving_then_approved_directly(
    conn: psycopg.Connection, out_dir: Path
) -> None:
    die("after saving the action", out_dir, "draft", "M02")
    main(["approve", saved_action(conn), "--as", "MGR01"], out_dir)
    assert_one_ticket(conn)


@pytest.mark.parametrize(
    "moment",
    [
        "inside the approval transaction",
        "after the approval",
        "inside the ticket transaction",
        "after the ticket",
    ],
)
def test_killed_while_approving_then_approved_again(
    conn: psycopg.Connection, out_dir: Path, moment: str
) -> None:
    main(["draft", "M02"], out_dir)
    approve = ["approve", saved_action(conn), "--as", "MGR01"]
    die(moment, out_dir, *approve)
    main(approve, out_dir)
    assert_one_ticket(conn)


def test_two_processes_approving_together_give_one_ticket(
    conn: psycopg.Connection, out_dir: Path
) -> None:
    main(["draft", "M02"], out_dir)
    approve = ["approve", saved_action(conn), "--as", "MGR01"]
    processes = [start("never", out_dir, *approve) for _ in range(2)]
    for process in processes:
        process.communicate(timeout=60)
    assert [process.returncode for process in processes] == [0, 0]
    assert_one_ticket(conn)
