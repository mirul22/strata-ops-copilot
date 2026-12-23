from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, Request
from fastapi import Path as InPath
from pydantic import BaseModel

from agent.actions import NotAllowed
from agent.models import (
    CHANGE_TICKET,
    ChangePayload,
    Payload,
    Status,
    TicketPayload,
    TicketState,
)
from agent.requests import log_denied, save_change, save_request
from agent.store import get_action
from agent.tools import ticket_place, ticket_state
from services.api.auth import CurrentUser, Database
from services.api.office_tools import (
    ChangeRequest,
    NothingToChange,
    NotYourUnit,
    OfficeTools,
    TicketRequest,
)

router = APIRouter()
# The office's old tickets, such as T0001, cannot be changed.
TicketId = Annotated[int, InPath(ge=1, le=999_999_999)]


class Requested(BaseModel):
    action_id: str
    status: Status
    draft: Payload


def office_tools(request: Request) -> OfficeTools:
    tools: OfficeTools = request.app.state.tools
    return tools


Tools = Annotated[OfficeTools, Depends(office_tools)]


@router.post("/tickets")
def request_ticket(
    body: TicketRequest, user: CurrentUser, conn: Database, tools: Tools
) -> Requested:
    """For a fault that did not come as a message. The manager still has to approve."""
    try:
        tools.draft_ticket(user, body)
    except NotYourUnit:
        log_denied(conn, body.unit_id, user.user_id, user.role, "not_own_unit")
        raise
    payload = TicketPayload(
        message_id=None,
        resident_id=user.user_id if user.role == "resident" else None,
        **body.model_dump(),
    )
    action_id = save_request(conn, payload, user.user_id, user.role)
    return waiting(conn, action_id)


@router.post("/tickets/{ticket_id}/change")
def request_change(
    ticket_id: TicketId,
    body: ChangeRequest,
    user: CurrentUser,
    conn: Database,
    tools: Tools,
) -> Requested:
    """The MCP server refuses a resident too. This check comes first so that the try is
    logged, and so that a resident cannot find out which tickets exist."""
    if user.role != "manager":
        log_denied(
            conn, None, user.user_id, user.role, "role_not_allowed", CHANGE_TICKET
        )
        raise NotAllowed("only a manager can change a ticket")
    before = ticket_state(conn, ticket_id)
    asked = body.model_dump(exclude_none=True)
    after = TicketState.model_validate(before.model_dump() | asked)
    if after == before:
        raise NothingToChange
    building, unit_id = ticket_place(conn, ticket_id)
    change = ChangePayload(
        ticket_id=ticket_id,
        building=building,
        unit_id=unit_id,
        before=before,
        after=after,
        requested_by=user.user_id,
    )
    tools.draft_change(user, change, body)
    return waiting(conn, save_change(conn, change, user.role))


def waiting(conn: psycopg.Connection, action_id: str) -> Requested:
    action = get_action(conn, action_id)
    return Requested(action_id=action_id, status=action.status, draft=action.payload)
