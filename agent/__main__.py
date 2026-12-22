import argparse
import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from agent import audit, store
from agent.actions import NotAllowed, action_id_for, decide, reject
from agent.draft import InvalidDraft, NotFromResident
from agent.graph import MessageChanged, State, build_graph, run, text_of
from agent.messages import UnknownMessage, read_message
from agent.mock import drafter_from_env
from agent.tools import WrongStatus, find_ticket
from ingest.__main__ import OUT_DIR
from rag.store import connect

EXPECTED = (
    FileNotFoundError,
    InvalidDraft,
    MessageChanged,
    NotAllowed,
    NotFromResident,
    WrongStatus,
)


@contextmanager
def checkpoints() -> Iterator[PostgresSaver]:
    with PostgresSaver.from_conn_string(os.environ["DATABASE_URL"]) as saver:
        # Plain values only. By default a checkpoint can name any Python class to
        # load, so writing to the table could run code here.
        saver.serde = JsonPlusSerializer(allowed_msgpack_modules=None)
        yield saver


def setup(conn: psycopg.Connection, out_dir: Path) -> None:
    residents = out_dir / "residents.csv"
    if not residents.exists():
        raise FileNotFoundError(f"{residents} is missing. Run python -m ingest first.")
    store.create_tables(conn)
    store.load_users(conn, residents)
    with checkpoints() as saver:
        saver.setup()
    print("The tables are ready.")


def draft(conn: psycopg.Connection, message_id: str, out_dir: Path) -> None:
    message = read_message(message_id, out_dir / "messages.jsonl")
    if message.sender_role != "resident":
        raise NotFromResident(f"{message_id} was sent by the office")
    action_id = action_id_for(message_id, text_of(message))
    decision = resume(conn, message_id, action_id, out_dir)["decision"]
    if decision["decision"] == "ticket":
        show(conn, action_id)
    else:
        print(f"{decision['decision']}: {decision['reason']}")


def resume(
    conn: psycopg.Connection, message_id: str, action_id: str, out_dir: Path
) -> State:
    with checkpoints() as saver:
        messages = out_dir / "messages.jsonl"
        graph = build_graph(conn, saver, drafter_from_env(), messages)
        return run(graph, message_id, action_id)


def show(conn: psycopg.Connection, action_id: str) -> None:
    action = store.get_action(conn, action_id)
    draft = action.payload
    status: str = action.status
    if status == "applied":
        status = f"ticket {find_ticket(conn, action_id)}"
    print(
        f"{action_id}  {status}  {draft.priority}  {draft.category}  "
        f"{draft.building} {draft.unit_id}  {draft.summary}"
    )


def decide_and_resume(
    conn: psycopg.Connection, args: argparse.Namespace, out_dir: Path
) -> None:
    if args.command == "approve":
        action = decide(conn, args.action, args.user, "approved")
    else:
        action = reject(conn, args.action, args.user, args.reason)
    resume(conn, action.payload.message_id, args.action, out_dir)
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
        except psycopg.errors.UndefinedTable:
            raise SystemExit("Run python -m agent setup first.") from None


if __name__ == "__main__":
    load_dotenv()
    main()
