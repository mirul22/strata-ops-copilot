"""Error replies. None of them repeats what was sent or what another service said."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

import httpx
import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from agent.actions import NotAllowed, TicketChanged
from agent.draft import InvalidDraft, NotFromResident
from agent.graph import MessageChanged
from agent.inbox import HasDraft
from agent.messages import UnknownMessage
from agent.requests import ClaimsDecision
from agent.store import UnknownAction
from agent.tools import NoSuchTicket, WrongStatus
from services.api.office_tools import (
    NoSuchUnit,
    NothingToChange,
    NotYourUnit,
    ToolsUnavailable,
)

logger = logging.getLogger(__name__)

REPLIES: dict[type[Exception], tuple[int, str]] = {
    NotAllowed: (403, "Only a manager can do this"),
    UnknownAction: (404, "There is no such action"),
    UnknownMessage: (404, "There is no such message"),
    NotFromResident: (409, "This message was sent by the office"),
    MessageChanged: (409, "The message changed after it was drafted"),
    HasDraft: (409, "This message has a ticket draft. Approve or reject that"),
    ClaimsDecision: (422, "A ticket cannot say that something is waived or approved"),
    NotYourUnit: (403, "This is not one of your units"),
    NoSuchUnit: (404, "There is no such unit"),
    NoSuchTicket: (404, "There is no such ticket"),
    NothingToChange: (422, "The ticket is already like that"),
    TicketChanged: (
        409,
        "The ticket changed after this draft. Reject it and ask again",
    ),
    ToolsUnavailable: (503, "The office tools cannot be reached"),
    WrongStatus: (409, "The action was already decided the other way"),
    InvalidDraft: (502, "The model gave no valid draft"),
    FileNotFoundError: (
        503,
        "The office files are missing. Run python -m ingest first",
    ),
    psycopg.errors.UndefinedTable: (503, "Run python -m agent setup first"),
    # A table from before an update.
    psycopg.errors.UndefinedColumn: (503, "Run python -m agent setup first"),
    psycopg.Error: (503, "The database is not ready"),
}


@contextmanager
def model_errors() -> Iterator[None]:
    try:
        yield
    except (RuntimeError, httpx.HTTPError) as error:
        logger.error("model call failed: %s", type(error).__name__)
        raise HTTPException(502, "The model could not be reached") from None


def wrong_request(request: Request, error: Exception) -> JSONResponse:
    """FastAPI's own reply repeats what was sent, which can hold an IC number."""
    assert isinstance(error, RequestValidationError)
    problems = [{"field": e["loc"][-1], "problem": e["msg"]} for e in error.errors()]
    return JSONResponse({"detail": problems}, 422)


def known_error(request: Request, error: Exception) -> JSONResponse:
    status, text = next(r for kind, r in REPLIES.items() if isinstance(error, kind))
    if status >= 500:
        logger.error("request failed: %s", type(error).__name__)
    return JSONResponse({"detail": text}, status)


def add_error_replies(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, wrong_request)
    for kind in REPLIES:
        app.add_exception_handler(kind, known_error)
