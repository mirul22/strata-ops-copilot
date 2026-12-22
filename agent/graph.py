from collections.abc import Hashable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal, TypedDict, cast

import psycopg
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt
from langsmith import tracing_context

from agent import audit
from agent.actions import action_id_for, apply, save_pending
from agent.draft import Drafter, draft, payload_for
from agent.messages import read_message
from agent.models import TicketDecision
from agent.store import get_action
from ingest.models import MessageEntry

MAX_STEPS = 10


class State(TypedDict, total=False):
    """Saved in every checkpoint, so it holds ids and the draft, never the message."""

    message_id: str
    action_id: str
    decision: dict[str, Any]


Graph = CompiledStateGraph[State, None, State, State]


class MessageChanged(Exception):
    pass


@contextmanager
def checkpoints(url: str) -> Iterator[PostgresSaver]:
    with PostgresSaver.from_conn_string(url) as saver:
        # Plain values only. By default a checkpoint can name any Python class to
        # load, so writing to the table could run code here.
        saver.serde = JsonPlusSerializer(allowed_msgpack_modules=None)
        yield saver


def text_of(message: MessageEntry) -> str:
    return f"{message.subject}\n{message.body}"


def build_graph(
    conn: psycopg.Connection,
    saver: BaseCheckpointSaver[str],
    model: Drafter,
    messages: Path,
) -> Graph:
    """After a crash a node runs again from its first line, so each one is safe to
    repeat."""

    def load(state: State) -> MessageEntry:
        message = read_message(state["message_id"], messages)
        if action_id_for(message.message_id, text_of(message)) != state["action_id"]:
            raise MessageChanged(f"{message.message_id} changed since it was drafted")
        return message

    def draft_ticket(state: State) -> State:
        return {"decision": draft(load(state), model).decision.model_dump()}

    def log_no_ticket(state: State) -> State:
        message = load(state)
        decision = TicketDecision.model_validate(state["decision"])
        audit.append_once(
            conn,
            audit.AuditEvent(
                event="denied" if decision.decision == "refuse" else "no_ticket",
                actor_id=message.resident_id or "",
                actor_role="resident",
                action_id=state["action_id"],
                message_id=message.message_id,
                unit_id=message.unit_id,
                requested_by=message.resident_id,
                reason=decision.reason,
            ),
        )
        return {}

    def save(state: State) -> State:
        message = load(state)
        decision = TicketDecision.model_validate(state["decision"])
        save_pending(conn, payload_for(message, decision), text_of(message))
        return {}

    def wait(state: State) -> State:
        # Only the table can end this loop. A value passed in when the run resumes
        # is ignored.
        while get_action(conn, state["action_id"]).status == "pending":
            interrupt(state["action_id"])
        return {}

    def apply_ticket(state: State) -> State:
        apply(conn, state["action_id"])
        return {}

    def after_draft(state: State) -> Literal["save", "log_no_ticket"]:
        is_ticket = state["decision"]["decision"] == "ticket"
        return "save" if is_ticket else "log_no_ticket"

    def after_wait(state: State) -> Hashable:
        rejected = get_action(conn, state["action_id"]).status == "rejected"
        return END if rejected else "apply_ticket"

    graph = StateGraph(State)
    graph.add_node("draft_ticket", draft_ticket)
    graph.add_node("log_no_ticket", log_no_ticket)
    graph.add_node("save", save)
    graph.add_node("wait", wait)
    graph.add_node("apply_ticket", apply_ticket)
    graph.add_edge(START, "draft_ticket")
    graph.add_conditional_edges("draft_ticket", after_draft)
    graph.add_edge("log_no_ticket", END)
    graph.add_edge("save", "wait")
    graph.add_conditional_edges("wait", after_wait, ["apply_ticket", END])
    graph.add_edge("apply_ticket", END)
    return graph.compile(checkpointer=saver)


def run(graph: Graph, message_id: str, action_id: str) -> State:
    """Start the run for this message, or continue it from where it stopped."""
    config: RunnableConfig = {
        "configurable": {"thread_id": action_id},
        "recursion_limit": MAX_STEPS,
    }
    saved = graph.get_state(config)
    if saved.values and not saved.next:
        return cast(State, saved.values)
    start: State = {"message_id": message_id, "action_id": action_id}
    # LangGraph brings a client for a hosted tracing service. Nothing is sent to it,
    # whatever the environment says.
    with tracing_context(enabled=False):
        # "sync" writes each checkpoint before the next step. The default writes in
        # the background, and a crash could lose the last one.
        graph.invoke(None if saved.values else start, config, durability="sync")
    return cast(State, graph.get_state(config).values)
