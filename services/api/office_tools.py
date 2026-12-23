"""Calls the MCP server, with a new token made for that server and this user."""

import asyncio
import logging
from pathlib import Path
from typing import Any, Literal, NamedTuple

import httpx2
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, ConfigDict, Field

from agent.models import Priority, Summary
from ingest.models import TicketCategory
from services.api.tokens import User, make_mcp_token
from services.api.units import units_for

logger = logging.getLogger(__name__)
MCP_URL = "http://127.0.0.1:8030/mcp"
TIMEOUT_SECONDS = 10


class NotYourUnit(Exception):
    pass


class NoSuchUnit(Exception):
    pass


class ToolsUnavailable(Exception):
    pass


REFUSALS = {"not_your_unit": NotYourUnit, "no_such_unit": NoSuchUnit}


class TicketRequest(BaseModel):
    # A field that is not listed, such as a user id or a status, is refused.
    model_config = ConfigDict(extra="forbid")

    building: Literal["MER", "CEM", "SER"]
    unit_id: str = Field(pattern=r"^[A-Z]-\d{2}-\d{2}$")
    category: TicketCategory
    priority: Priority
    summary: Summary


class OfficeTools(NamedTuple):
    url: str
    secret: str
    residents: Path

    def draft_ticket(self, user: User, request: TicketRequest) -> None:
        """Returns only if the server allows this ticket for this user."""
        token = make_mcp_token(user, units_for(user, self.residents), self.secret)
        asked = request.model_dump()
        try:
            call = call_tool(self.url, token, "create_or_triage_ticket", asked)
            draft, refused = asyncio.run(call)
        except (ExceptionGroup, MCPError, httpx2.HTTPError, TimeoutError) as error:
            logger.error("tool call failed: %s", kinds(error))
            raise ToolsUnavailable from None
        if refused:
            why = str(draft.get("error"))
            logger.warning("tool refused: %s", why)
            raise REFUSALS.get(why, ToolsUnavailable)
        if draft != asked:
            # The manager must see what the user asked for, and nothing else.
            logger.error("the tool changed the draft")
            raise ToolsUnavailable


async def call_tool(
    url: str, token: str, name: str, arguments: dict[str, Any]
) -> tuple[dict[str, Any], bool]:
    headers = {"Authorization": f"Bearer {token}"}
    async with (
        asyncio.timeout(TIMEOUT_SECONDS),
        httpx2.AsyncClient(headers=headers, timeout=TIMEOUT_SECONDS) as http,
        Client(streamable_http_client(url, http_client=http)) as client,
    ):
        result = await client.call_tool(name, arguments)
        return result.structured_content or {}, result.is_error


def kinds(error: BaseException) -> str:
    """The full message can hold the address or the reply, so only its kind is kept."""
    if isinstance(error, BaseExceptionGroup):
        return ", ".join(kinds(inner) for inner in error.exceptions)
    return type(error).__name__
