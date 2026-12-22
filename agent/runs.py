"""Starts and continues runs, for both the commands and the API."""

from pathlib import Path
from typing import NamedTuple

import psycopg

from agent.actions import action_id_for
from agent.draft import Drafter, NotFromResident
from agent.graph import State, build_graph, checkpoints, run, text_of
from agent.messages import UnknownMessage, read_message
from agent.models import Action, TicketDecision, clean

# Any fixed number works, as long as no other two-number lock in this database uses it.
RUN_LOCK = 7_204


class Setup(NamedTuple):
    database_url: str
    messages: Path
    model: Drafter


def start_run(
    conn: psycopg.Connection, setup: Setup, message_id: str
) -> tuple[str, TicketDecision]:
    """Draft from a message, or return what was drafted before."""
    message = read_message(message_id, setup.messages)
    if message.sender_role != "resident":
        raise NotFromResident(f"{message_id} was sent by the office")
    action_id = action_id_for(message_id, text_of(message))
    state = continue_run(conn, setup, message_id, action_id)
    return action_id, TicketDecision.model_validate(state["decision"])


def continue_run(
    conn: psycopg.Connection, setup: Setup, message_id: str, action_id: str
) -> State:
    """One at a time per action. Two runs side by side could each ask the model, and
    get different answers."""
    lock = (RUN_LOCK, action_id)
    conn.execute("SELECT pg_advisory_lock(%s, hashtext(%s))", lock)
    try:
        with checkpoints(setup.database_url) as saver:
            graph = build_graph(conn, saver, setup.model, setup.messages)
            return run(graph, message_id, action_id)
    finally:
        # A broken connection has already let go of the lock.
        if not conn.broken:
            conn.execute("SELECT pg_advisory_unlock(%s, hashtext(%s))", lock)


def source_text(action: Action, messages: Path) -> str | None:
    """The resident's own words, or None if they are no longer the text that the draft
    was made from."""
    message_id = action.payload.message_id
    try:
        message = read_message(message_id, messages)
    except UnknownMessage:
        return None
    text = text_of(message)
    return clean(text) if action_id_for(message_id, text) == action.action_id else None
