import argparse
import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from agent import audit, store
from agent.actions import NotAllowed, TicketChanged, decide, reject
from agent.draft import InvalidDraft, NotFromResident
from agent.graph import MessageChanged, checkpoints
from agent.messages import UnknownMessage
from agent.mock import drafter_from_env
from agent.models import Action, Payload, TicketPayload
from agent.runs import Setup, finish, source_text, start_run
from agent.tools import WrongStatus, ticket_number
from ingest.__main__ import OUT_DIR
from rag.store import connect

EXPECTED = (
    FileNotFoundError,
    InvalidDraft,
    MessageChanged,
    NotAllowed,
    NotFromResident,
    TicketChanged,
    WrongStatus,
)


def setup(conn: psycopg.Connection, out_dir: Path) -> None:
    residents = out_dir / "residents.csv"
    if not residents.exists():
        raise FileNotFoundError(f"{residents} is missing. Run python -m ingest first.")
    store.create_tables(conn)
    store.load_users(conn, residents)
    with checkpoints(os.environ["DATABASE_URL"]) as saver:
        saver.setup()
    print("The tables are ready.")


def setup_from_env(out_dir: Path) -> Setup:
    messages = out_dir / "messages.jsonl"
    return Setup(os.environ["DATABASE_URL"], messages, drafter_from_env())


def draft(conn: psycopg.Connection, message_id: str, out_dir: Path) -> None:
    action_id, decision = start_run(conn, setup_from_env(out_dir), message_id)
    if decision.decision == "ticket":
        show(conn, action_id)
    else:
        print(f"{decision.decision}: {decision.reason}")


def show(conn: psycopg.Connection, action_id: str) -> None:
    action = store.get_action(conn, action_id)
    draft = action.payload
    status: str = action.status
    if status == "applied":
        status = f"ticket {ticket_number(conn, action)}"
    print(
        f"{action_id}  {status}  {what(draft)}  {draft.building} {draft.unit_id}"
        + (f"  {draft.summary}" if isinstance(draft, TicketPayload) else "")
    )


def what(draft: Payload) -> str:
    if isinstance(draft, TicketPayload):
        return f"{draft.priority}  {draft.category}"
    before, after = draft.before.model_dump(), draft.after.model_dump()
    changes = [
        f"{field} {before[field]} to {after[field]}"
        for field in before
        if before[field] != after[field]
    ]
    return f"change ticket {draft.ticket_id}: {', '.join(changes)}"


def origin(action: Action, messages: Path) -> str:
    if action.payload.message_id is None:
        return f"Asked for by {action.payload.requested_by}, without a message."
    words = source_text(action, messages)
    return words or "The message changed after this draft."


def decide_and_resume(
    conn: psycopg.Connection, args: argparse.Namespace, out_dir: Path
) -> None:
    if args.command == "approve":
        decide(conn, args.action, args.user, "approved")
    else:
        reject(conn, args.action, args.user, args.reason)
    finish(conn, setup_from_env(out_dir), args.action)
    show(conn, args.action)


def verify_audit(conn: psycopg.Connection) -> None:
    result = audit.verify(conn)
    if result.problem:
        raise SystemExit(f"The audit log is broken: {result.problem}")
    rows = "1 row" if result.rows == 1 else f"{result.rows} rows"
    print(f"The audit log is intact: {rows}, last hash {result.last_hash}")


def parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m agent")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="create the tables and load the users")
    commands.add_parser("draft", help="draft a ticket from one message").add_argument(
        "message"
    )
    commands.add_parser("pending", help="list what waits for the manager")
    for name in ("approve", "reject"):
        command = commands.add_parser(name)
        command.add_argument("action")
        command.add_argument("--as", dest="user", required=True, metavar="USER_ID")
        if name == "reject":
            command.add_argument("--reason", required=True)
    commands.add_parser("verify-audit", help="check the audit log for changes")
    return parser.parse_args(argv)


def run_command(
    conn: psycopg.Connection, args: argparse.Namespace, out_dir: Path
) -> None:
    match args.command:
        case "setup":
            setup(conn, out_dir)
        case "draft":
            draft(conn, args.message, out_dir)
        case "pending":
            for action in store.open_actions(conn):
                show(conn, action.action_id)
                print(f"    {origin(action, out_dir / 'messages.jsonl')}")
        case "verify-audit":
            verify_audit(conn)
        case _:
            decide_and_resume(conn, args, out_dir)


def main(argv: list[str] | None = None, out_dir: Path = OUT_DIR) -> None:
    args = parse(argv)
    with connect() as conn:
        # Each step commits by itself, so a crash cannot undo an earlier one.
        conn.autocommit = True
        try:
            run_command(conn, args, out_dir)
        except EXPECTED as error:
            raise SystemExit(str(error)) from None
        except (store.UnknownAction, UnknownMessage) as error:
            raise SystemExit(f"There is no {error}") from None
        except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn):
            raise SystemExit("Run python -m agent setup first.") from None


if __name__ == "__main__":
    load_dotenv()
    main()
