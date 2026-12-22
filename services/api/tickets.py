from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi import Path as InPath
from pydantic import BaseModel, ConfigDict, Field

from agent import audit
from agent.actions import decide, reject
from agent.inbox import OpenMessage, mark_handled, open_messages
from agent.messages import UnknownMessage, read_message
from agent.models import Status, TicketPayload
from agent.runs import Setup, continue_run, source_text, start_run
from agent.store import get_action, open_actions
from agent.tools import find_ticket
from services.api.auth import CurrentUser, Database, manager
from services.api.errors import model_errors
from services.api.tokens import User

router = APIRouter()
MessageId = Annotated[str, InPath(pattern=r"^[A-Z]\d{2,6}$")]
ActionId = Annotated[str, InPath(pattern=r"^[0-9a-f]{16}$")]


class Drafted(BaseModel):
    decision: str
    reason: str
    action_id: str | None = None
    status: Status | None = None
    draft: TicketPayload | None = None


class Waiting(BaseModel):
    action_id: str
    status: Status
    draft: TicketPayload
    # The resident's own words, or null if they changed after the draft.
    message: str | None


class Decided(BaseModel):
    action_id: str
    status: Status
    ticket_id: int | None


class Rejection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=300)


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(default="", max_length=300)


class Handled(BaseModel):
    message_id: str


def setup(request: Request) -> Setup:
    found: Setup = request.app.state.setup
    return found


AgentSetup = Annotated[Setup, Depends(setup)]


@router.post("/messages/{message_id}/draft")
def draft(
    message_id: MessageId, user: CurrentUser, conn: Database, agent: AgentSetup
) -> Drafted:
    check_sender(conn, user, message_id, agent)
    with model_errors():
        action_id, decision = start_run(conn, agent, message_id)
    if decision.decision != "ticket":
        return Drafted(decision=decision.decision, reason=decision.reason)
    action = get_action(conn, action_id)
    return Drafted(
        decision=decision.decision,
        reason=decision.reason,
        action_id=action_id,
        status=action.status,
        draft=action.payload,
    )


def check_sender(
    conn: psycopg.Connection, user: User, message_id: str, agent: Setup
) -> None:
    """Someone else's message gets the same reply as one that does not exist."""
    message = read_message(message_id, agent.messages)
    if user.role == "manager" or message.resident_id == user.user_id:
        return
    audit.append(
        conn,
        audit.AuditEvent(
            event="denied",
            actor_id=user.user_id,
            actor_role=user.role,
            message_id=message_id,
            reason="not_own_message",
        ),
    )
    raise UnknownMessage(message_id)


@router.get("/messages/open", dependencies=[Depends(manager)])
def open_list(conn: Database, agent: AgentSetup) -> list[OpenMessage]:
    return open_messages(conn, agent.messages)


# Like approving, this checks the role itself so that a resident's try is logged.
@router.post("/messages/{message_id}/handled")
def handled(
    message_id: MessageId,
    user: CurrentUser,
    conn: Database,
    agent: AgentSetup,
    body: Note | None = None,
) -> Handled:
    note = body.note if body else ""
    mark_handled(conn, agent.messages, message_id, user.user_id, note)
    return Handled(message_id=message_id)


@router.get("/actions", dependencies=[Depends(manager)])
def waiting(conn: Database, agent: AgentSetup) -> list[Waiting]:
    return [
        Waiting(
            action_id=action.action_id,
            status=action.status,
            draft=action.payload,
            message=source_text(action, agent.messages),
        )
        for action in open_actions(conn)
    ]


# Both use the same check as the commands. It also logs a resident who tries, which a
# refusal here first would skip.
@router.post("/actions/{action_id}/approve")
def approve_action(
    action_id: ActionId, user: CurrentUser, conn: Database, agent: AgentSetup
) -> Decided:
    decide(conn, action_id, user.user_id, "approved")
    return finish(conn, agent, action_id)


@router.post("/actions/{action_id}/reject")
def reject_action(
    action_id: ActionId,
    body: Rejection,
    user: CurrentUser,
    conn: Database,
    agent: AgentSetup,
) -> Decided:
    reject(conn, action_id, user.user_id, body.reason)
    return finish(conn, agent, action_id)


def finish(conn: psycopg.Connection, agent: Setup, action_id: str) -> Decided:
    message_id = get_action(conn, action_id).payload.message_id
    continue_run(conn, agent, message_id, action_id)
    status = get_action(conn, action_id).status
    ticket_id = find_ticket(conn, action_id) if status == "applied" else None
    return Decided(action_id=action_id, status=status, ticket_id=ticket_id)
