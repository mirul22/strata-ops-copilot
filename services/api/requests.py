from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from agent.models import Status, TicketPayload
from agent.requests import log_denied, save_request
from agent.store import get_action
from services.api.auth import CurrentUser, Database
from services.api.office_tools import NotYourUnit, OfficeTools, TicketRequest

router = APIRouter()


class Requested(BaseModel):
    action_id: str
    status: Status
    draft: TicketPayload


def office_tools(request: Request) -> OfficeTools:
    tools: OfficeTools = request.app.state.tools
    return tools


@router.post("/tickets")
def request_ticket(
    body: TicketRequest,
    user: CurrentUser,
    conn: Database,
    tools: Annotated[OfficeTools, Depends(office_tools)],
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
    action = get_action(conn, action_id)
    return Requested(action_id=action_id, status=action.status, draft=action.payload)
