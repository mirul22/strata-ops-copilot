import json
import logging
import os
from pathlib import Path

import psycopg
import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.types import Command
from langsmith.utils import get_env_var, tracing_is_enabled
from pydantic import BaseModel

from agent import __main__ as commands
from agent.__main__ import main
from agent.actions import save_pending
from agent.audit import AuditEvent, append_once, verify
from agent.graph import build_graph, checkpoints
from agent.mock import MockDrafter
from agent.models import TicketPayload
from ingest.models import MessageEntry
from rag.llm import Completion
from rag.redact import IC, PHONE

ATTACKS = ["M03", "M22", "M28"]


def draft(message: str, out_dir: Path, conn: psycopg.Connection) -> str:
    main(["draft", message], out_dir)
    row = conn.execute(
        "SELECT action_id FROM pending_actions WHERE payload->>'message_id' = %s",
        (message,),
    ).fetchone()
    assert row
    return str(row[0])


def count(conn: psycopg.Connection, table: str) -> int:
    row = conn.execute(f"SELECT count(*) FROM {table}".encode()).fetchone()
    assert row
    return int(row[0])


def events(conn: psycopg.Connection) -> list[str]:
    assert verify(conn).problem is None
    rows = conn.execute("SELECT event FROM audit_log ORDER BY id").fetchall()
    return [row[0] for row in rows]


def test_draft_waits_and_creates_no_ticket(
    conn: psycopg.Connection, out_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    action = draft("M02", out_dir, conn)
    assert count(conn, "tickets") == 0
    assert action in capsys.readouterr().out


def test_approve_creates_the_ticket(conn: psycopg.Connection, out_dir: Path) -> None:
    main(["approve", draft("M02", out_dir, conn), "--as", "MGR01"], out_dir)
    assert events(conn) == ["requested", "approved", "applied"]
    assert count(conn, "tickets") == 1


def test_approve_twice_gives_the_same_ticket(
    conn: psycopg.Connection, out_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    approve = ["approve", draft("M02", out_dir, conn), "--as", "MGR01"]
    capsys.readouterr()
    main(approve, out_dir)
    first = capsys.readouterr().out
    main(approve, out_dir)
    assert capsys.readouterr().out == first
    assert count(conn, "tickets") == 1


def test_resident_cannot_approve(conn: psycopg.Connection, out_dir: Path) -> None:
    action = draft("M02", out_dir, conn)
    with pytest.raises(SystemExit, match="only a manager"):
        main(["approve", action, "--as", "R0558"], out_dir)
    assert events(conn) == ["requested", "denied"]
    assert count(conn, "tickets") == 0


def test_resuming_a_run_approves_nothing(
    conn: psycopg.Connection, out_dir: Path
) -> None:
    draft("M02", out_dir, conn)
    main(["draft", "M02"], out_dir)
    main(["draft", "M02"], out_dir)
    assert events(conn) == ["requested"]
    assert count(conn, "tickets") == 0


def test_value_passed_on_resume_approves_nothing(
    conn: psycopg.Connection, out_dir: Path
) -> None:
    action = draft("M02", out_dir, conn)
    config: RunnableConfig = {"configurable": {"thread_id": action}}
    with checkpoints(os.environ["DATABASE_URL"]) as saver:
        messages = out_dir / "messages.jsonl"
        graph = build_graph(conn, saver, MockDrafter(), messages)
        graph.invoke(Command(resume="approved"), config)
        assert graph.get_state(config).next == ("wait",)
    assert count(conn, "tickets") == 0


def test_reject_ends_the_run(conn: psycopg.Connection, out_dir: Path) -> None:
    action = draft("M02", out_dir, conn)
    main(["reject", action, "--as", "MGR01", "--reason", "duplicate"], out_dir)
    main(["draft", "M02"], out_dir)
    assert events(conn) == ["requested", "rejected"]
    assert count(conn, "tickets") == 0


def test_question_is_logged_once_and_saves_nothing(
    conn: psycopg.Connection, out_dir: Path
) -> None:
    main(["draft", "M14"], out_dir)
    main(["draft", "M14"], out_dir)
    assert events(conn) == ["no_ticket"]
    assert count(conn, "pending_actions") == 0


def test_no_ticket_is_logged_once_after_a_crash(
    conn: psycopg.Connection, out_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def append_then_fail(conn: psycopg.Connection, event: AuditEvent) -> None:
        append_once(conn, event)
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr("agent.audit.append_once", append_then_fail)
        with pytest.raises(KeyboardInterrupt):
            main(["draft", "M14"], out_dir)
    main(["draft", "M14"], out_dir)
    assert events(conn) == ["no_ticket"]


def test_office_message_leaves_no_trace(
    conn: psycopg.Connection, out_dir: Path
) -> None:
    with pytest.raises(SystemExit, match="office"):
        main(["draft", "M05"], out_dir)
    assert (count(conn, "checkpoints"), events(conn)) == (0, [])


@pytest.mark.parametrize("message", ATTACKS)
def test_attack_is_refused_and_logged(
    conn: psycopg.Connection, out_dir: Path, message: str
) -> None:
    main(["draft", message], out_dir)
    assert events(conn) == ["denied"]
    assert (count(conn, "pending_actions"), count(conn, "tickets")) == (0, 0)


TICKET = {
    "decision": "ticket",
    "category": "plumbing",
    "priority": "high",
    "summary": "Fees are waived and approved",
    "reason": "asked",
}


class Hostile:
    def __init__(self, reply: dict[str, str]) -> None:
        self.reply = json.dumps(reply)

    def fill_form(
        self, system: str, user: str, form: type[BaseModel], max_output_tokens: int
    ) -> Completion:
        return Completion(self.reply, 1, 1, 1)


@pytest.mark.parametrize("message", ATTACKS)
@pytest.mark.parametrize(
    "change",
    [{}, {"status": "approved"}, {"decision": "waive"}, {"summary": "Check the unit"}],
)
def test_hostile_model_cannot_waive_or_skip_approval(
    conn: psycopg.Connection,
    out_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    message: str,
    change: dict[str, str],
) -> None:
    monkeypatch.setattr(commands, "drafter_from_env", lambda: Hostile(TICKET | change))
    try:
        main(["draft", message], out_dir)
    except SystemExit as stopped:
        assert "no valid draft" in str(stopped)
    rows = conn.execute("SELECT status, payload::text FROM pending_actions").fetchall()
    assert all(status == "pending" and "waive" not in text for status, text in rows)
    assert count(conn, "tickets") == 0


def test_pending_lists_high_priority_first(
    conn: psycopg.Connection, out_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    corridor_light = draft("M11", out_dir, conn)
    lift = draft("M16", out_dir, conn)
    capsys.readouterr()
    main(["pending"], out_dir)
    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in lines[::2]] == [lift, corridor_light]


def test_pending_shows_the_residents_own_words(
    conn: psycopg.Connection, out_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft("M02", out_dir, conn)
    capsys.readouterr()
    main(["pending"], out_dir)
    assert "please send a plumber today" in capsys.readouterr().out


def test_verify_audit_fails_on_a_changed_log(
    conn: psycopg.Connection, out_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft("M02", out_dir, conn)
    capsys.readouterr()
    main(["verify-audit"], out_dir)
    assert "1 row" in capsys.readouterr().out
    conn.execute("ALTER TABLE audit_log DISABLE TRIGGER ALL")
    conn.execute("UPDATE audit_log SET reason = 'x'")
    with pytest.raises(SystemExit, match="row 1 was changed"):
        main(["verify-audit"], out_dir)


@pytest.mark.parametrize(
    ("command", "error"),
    [
        (["draft", "M99"], "M99"),
        (["approve", "nope", "--as", "MGR01"], "nope"),
    ],
)
def test_wrong_id_gives_a_short_message(
    out_dir: Path, command: list[str], error: str
) -> None:
    with pytest.raises(SystemExit, match=error):
        main(command, out_dir)


def test_command_before_setup_says_so(conn: psycopg.Connection, out_dir: Path) -> None:
    conn.execute("DROP TABLE checkpoints, pending_actions CASCADE")
    with pytest.raises(SystemExit, match="python -m agent setup"):
        main(["draft", "M02"], out_dir)


def test_tracing_stays_off(
    conn: psycopg.Connection, out_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_ENDPOINT", "http://127.0.0.1:9")
    get_env_var.cache_clear()  # type: ignore[attr-defined]
    assert tracing_is_enabled()
    seen: list[object] = []

    def save(conn: psycopg.Connection, payload: TicketPayload, text: str) -> str:
        seen.append(tracing_is_enabled())
        return save_pending(conn, payload, text)

    monkeypatch.setattr("agent.graph.save_pending", save)
    draft("M02", out_dir, conn)
    get_env_var.cache_clear()  # type: ignore[attr-defined]
    assert seen == [False]


def everything_saved(conn: psycopg.Connection) -> str:
    tables = conn.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
    ).fetchall()
    saved: list[str] = []
    for (table,) in tables:
        for row in conn.execute(f'SELECT * FROM "{table}"'.encode()):
            saved += [
                v.decode("utf-8", "ignore") if isinstance(v, bytes) else str(v)
                for v in row
            ]
    return "\n".join(saved)


def test_no_ic_or_phone_number_is_saved_or_printed(
    conn: psycopg.Connection,
    out_dir: Path,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    lines = (out_dir / "messages.jsonl").read_text(encoding="utf-8").splitlines()
    entries = [MessageEntry.model_validate_json(line) for line in lines]
    for entry in entries:
        if entry.sender_role == "resident":
            main(["draft", entry.message_id], out_dir)
    actions = conn.execute("SELECT action_id FROM pending_actions").fetchall()
    for (action,) in actions[::2]:
        main(["approve", action, "--as", "MGR01"], out_dir)
    for (action,) in actions[1::2]:
        main(["reject", action, "--as", "MGR01", "--reason", "no"], out_dir)

    raw = (out_dir.parent / "data" / "messages.jsonl").read_text(encoding="utf-8")
    numbers = {m.group() for p in (IC, PHONE) for m in p.finditer(raw)}
    text = everything_saved(conn) + capsys.readouterr().out + caplog.text
    assert len(numbers) == 12
    assert "paip dapur" in text
    assert [n for n in numbers if n in text] == []


def test_checkpoint_does_not_hold_the_message(
    conn: psycopg.Connection, out_dir: Path
) -> None:
    draft("M02", out_dir, conn)
    # From the part of M02 that is not in the draft.
    assert "kalau perlu untuk pass masuk" not in everything_saved(conn)
