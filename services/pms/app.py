"""Stands in for the office's own property system. Every request only reads."""

import logging
import os
import secrets
from pathlib import Path
from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from psycopg.rows import class_row

from services.api.auth import Database
from services.api.errors import add_error_replies
from services.api.tokens import check_secret
from services.pms.data import (
    INGEST_OUT,
    Arrears,
    Records,
    Ticket,
    Unit,
    UnknownUnit,
    load,
)

logger = logging.getLogger(__name__)
key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

# Counted in the office's own time zone, so a ticket opened at 1 am has the right day.
APPROVED_TICKETS = """
SELECT ticket_id::text, 'agent' AS source, category, priority, status, summary,
    (opened_at AT TIME ZONE 'Asia/Kuala_Lumpur')::date AS opened_on,
    (closed_at AT TIME ZONE 'Asia/Kuala_Lumpur')::date AS closed_on
FROM tickets WHERE building = %s AND unit_id = %s
"""


def check_key(
    request: Request, sent: Annotated[str | None, Depends(key_header)]
) -> None:
    expected: str = request.app.state.key
    if not secrets.compare_digest((sent or "").encode(), expected.encode()):
        logger.warning("service key refused")
        raise HTTPException(401, "Wrong service key")


def loaded(request: Request) -> Records:
    records: Records = request.app.state.records
    return records


OfficeRecords = Annotated[Records, Depends(loaded)]

# The key is checked before anything else, so a caller without it learns nothing.
router = APIRouter(dependencies=[Depends(check_key)])


@router.get("/units/{building}/{unit_id}/arrears")
def arrears(building: str, unit_id: str, records: OfficeRecords) -> Arrears:
    return records.arrears((building, unit_id))


@router.get("/units/{building}/{unit_id}/tickets")
def tickets(
    building: str, unit_id: str, records: OfficeRecords, conn: Database
) -> list[Ticket]:
    """The newest first."""
    unit = (building, unit_id)
    found = records.old_tickets(unit) + approved_tickets(conn, unit)
    return sorted(found, key=lambda ticket: ticket.opened_on, reverse=True)


def approved_tickets(conn: psycopg.Connection, unit: Unit) -> list[Ticket]:
    with conn.cursor(row_factory=class_row(Ticket)) as cur:
        return cur.execute(APPROVED_TICKETS, unit).fetchall()


def unknown_unit(request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": "No such unit"}, 404)


def create_app(folder: Path = INGEST_OUT) -> FastAPI:
    app = FastAPI(title="Property records")
    app.state.key = check_secret(os.environ.get("PMS_API_KEY"), "PMS_API_KEY")
    app.state.records = load(folder)
    app.include_router(router)
    add_error_replies(app)
    app.add_exception_handler(UnknownUnit, unknown_unit)
    return app
