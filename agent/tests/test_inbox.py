from pathlib import Path

import psycopg
import pytest

from agent.actions import NotAllowed, decide, reject
from agent.audit import verify
from agent.draft import NotFromResident
from agent.inbox import HasDraft, mark_handled, open_messages
from agent.messages import read_messages
from agent.mock import MockDrafter
from agent.runs import Setup, start_run
from agent.store import open_actions


@pytest.fixture
def setup(url: str, out_dir: Path) -> Setup:
    return Setup(url, out_dir / "messages.jsonl", MockDrafter())


def ids(conn: psycopg.Connection, setup: Setup) -> list[str]:
    return [m.message_id for m in open_messages(conn, setup.messages)]


def events(conn: psycopg.Connection) -> list[tuple[str, str, str]]:
    assert verify(conn).problem is None
    query = "SELECT event, actor_id, reason FROM audit_log ORDER BY id"
    return [(str(a), str(b), str(c)) for a, b, c in conn.execute(query)]


def test_unread_messages_are_open(conn: psycopg.Connection, setup: Setup) -> None:
    found = open_messages(conn, setup.messages)
    assert len(found) == 25
    assert {m.why for m in found} == {"not_read"}


def test_oldest_message_comes_first(conn: psycopg.Connection, setup: Setup) -> None:
    sent = [m.sent_at for m in open_messages(conn, setup.messages)]
    assert sent == sorted(sent)


@pytest.mark.parametrize(
    ("message", "why", "reason"),
    [
        ("M14", "no_ticket", "no fault found"),
        ("M03", "refused", "asks for a waiver or to skip approval"),
    ],
)
def test_message_with_no_ticket_says_why(
    conn: psycopg.Connection, setup: Setup, message: str, why: str, reason: str
) -> None:
    start_run(conn, setup, message)
    (found,) = [
        m for m in open_messages(conn, setup.messages) if m.message_id == message
    ]
    assert (found.why, found.reason) == (why, reason)
    assert found.message


def test_message_stays_open_when_the_model_fails(
    conn: psycopg.Connection, setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object) -> None:
        raise RuntimeError

    monkeypatch.setattr(MockDrafter, "fill_form", fail)
    with pytest.raises(RuntimeError):
        start_run(conn, setup, "M02")
    assert "M02" in ids(conn, setup)


def test_handled_message_leaves_the_list(
    conn: psycopg.Connection, setup: Setup
) -> None:
    mark_handled(conn, setup.messages, "M14", "MGR01", "called them")
    assert "M14" not in ids(conn, setup)
    assert events(conn) == [("handled", "MGR01", "called them")]


def test_handling_twice_changes_nothing(conn: psycopg.Connection, setup: Setup) -> None:
    mark_handled(conn, setup.messages, "M14", "MGR01", "called them")
    mark_handled(conn, setup.messages, "M14", "MGR01", "again")
    assert events(conn) == [("handled", "MGR01", "called them")]


def test_message_that_changed_is_open_again(
    conn: psycopg.Connection, setup: Setup, tmp_path: Path
) -> None:
    mark_handled(conn, setup.messages, "M14", "MGR01", "")
    text = setup.messages.read_text(encoding="utf-8")
    changed = tmp_path / "messages.jsonl"
    lines = [
        line.replace('"body":"', '"body":"PS ') if '"M14"' in line else line
        for line in text.splitlines()
    ]
    changed.write_text("\n".join(lines), encoding="utf-8")
    assert "M14" in ids(conn, setup._replace(messages=changed))


def test_resident_cannot_mark_a_message_and_the_try_is_logged(
    conn: psycopg.Connection, setup: Setup
) -> None:
    with pytest.raises(NotAllowed):
        mark_handled(conn, setup.messages, "M14", "R0558", "")
    assert "M14" in ids(conn, setup)
    assert events(conn) == [("denied", "R0558", "role_not_allowed")]


def test_refused_try_does_not_look_like_a_refused_message(
    conn: psycopg.Connection, setup: Setup
) -> None:
    with pytest.raises(NotAllowed):
        mark_handled(conn, setup.messages, "M14", "R0558", "")
    (found,) = [m for m in open_messages(conn, setup.messages) if m.message_id == "M14"]
    assert found.why == "not_read"


def test_refused_try_does_not_hide_a_later_refusal(
    conn: psycopg.Connection, setup: Setup
) -> None:
    with pytest.raises(NotAllowed):
        mark_handled(conn, setup.messages, "M03", "R0558", "")
    start_run(conn, setup, "M03")
    (found,) = [m for m in open_messages(conn, setup.messages) if m.message_id == "M03"]
    assert found.why == "refused"
    assert found.reason == "asks for a waiver or to skip approval"


def test_message_with_a_draft_is_decided_there(
    conn: psycopg.Connection, setup: Setup
) -> None:
    start_run(conn, setup, "M02")
    with pytest.raises(HasDraft):
        mark_handled(conn, setup.messages, "M02", "MGR01", "")


def test_message_marked_by_mistake_can_still_be_drafted(
    conn: psycopg.Connection, setup: Setup
) -> None:
    mark_handled(conn, setup.messages, "M02", "MGR01", "")
    action, _ = start_run(conn, setup, "M02")
    assert [a.action_id for a in open_actions(conn)] == [action]


def test_office_message_cannot_be_marked(
    conn: psycopg.Connection, setup: Setup
) -> None:
    with pytest.raises(NotFromResident):
        mark_handled(conn, setup.messages, "M05", "MGR01", "")


def test_note_is_masked(conn: psycopg.Connection, setup: Setup) -> None:
    mark_handled(conn, setup.messages, "M14", "MGR01", "IC 900101-14-5678")
    row = conn.execute("SELECT note FROM handled_messages").fetchone()
    assert row == ("IC [IC]",)
    assert events(conn) == [("handled", "MGR01", "IC [IC]")]


def test_crash_while_marking_leaves_the_message_open(
    conn: psycopg.Connection, setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("agent.audit.append", fail)
    with pytest.raises(KeyboardInterrupt):
        mark_handled(conn, setup.messages, "M14", "MGR01", "")
    assert "M14" in ids(conn, setup)


def test_every_resident_message_is_in_exactly_one_place(
    conn: psycopg.Connection, setup: Setup
) -> None:
    residents = [
        m.message_id
        for m in read_messages(setup.messages)
        if m.sender_role == "resident"
    ]
    # The last five stay unread.
    for message in residents[:-5]:
        start_run(conn, setup, message)
    actions = conn.execute("SELECT action_id FROM pending_actions").fetchall()
    decide(conn, actions[0][0], "MGR01", "approved")
    reject(conn, actions[1][0], "MGR01", "duplicate")
    before = ids(conn, setup)
    mark_handled(conn, setup.messages, before[0], "MGR01", "")

    drafted = "SELECT payload->>'message_id' FROM pending_actions"
    places = [
        *(row[0] for row in conn.execute(drafted.encode())),
        *(row[0] for row in conn.execute("SELECT message_id FROM handled_messages")),
        *ids(conn, setup),
    ]
    assert sorted(places) == sorted(residents)
    assert len(actions) > 2
