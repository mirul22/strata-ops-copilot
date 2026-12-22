import logging
import os
from collections.abc import Iterator
from typing import Annotated, Literal

import httpx
import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from agent.store import role_of
from rag.ask import answer_question
from rag.llm import provider_from_env
from rag.store import connect
from services.api.tokens import InvalidToken, User, check_secret, read_token

logger = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)


class Question(BaseModel):
    # A field that is not listed, such as a user id, is refused.
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=500)
    building: Literal["MER", "CEM", "SER"]


class Answer(BaseModel):
    answer: str


def database() -> Iterator[psycopg.Connection]:
    with connect() as conn:
        # Each step commits by itself, as in the agent's commands.
        conn.autocommit = True
        yield conn


def token_user(
    request: Request,
    sent: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    try:
        return read_token(sent.credentials if sent else "", request.app.state.secret)
    except InvalidToken as error:
        raise not_signed_in(str(error)) from None


# The token is checked first, so a request without a valid one opens no connection.
def current_user(
    user: Annotated[User, Depends(token_user)],
    conn: Annotated[psycopg.Connection, Depends(database)],
) -> User:
    """The role is compared with the users table on every request, so someone who was
    removed or changed is stopped before the token expires."""
    if role_of(conn, user.user_id) != user.role:
        raise not_signed_in("role does not match the users table")
    return user


def not_signed_in(why: str) -> HTTPException:
    logger.warning("token refused: %s", why)
    return HTTPException(401, "Not signed in", {"WWW-Authenticate": "Bearer"})


def ask(
    body: Question,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    conn: Annotated[psycopg.Connection, Depends(database)],
) -> Answer:
    provider = request.app.state.provider
    try:
        result = answer_question(conn, body.question, provider, body.building)
    except (RuntimeError, httpx.HTTPError) as error:
        logger.error("model call failed: %s", type(error).__name__)
        raise HTTPException(502, "The model could not be reached") from None
    return Answer(answer=result.text)


def wrong_request(request: Request, error: Exception) -> JSONResponse:
    """FastAPI's own reply repeats what was sent, which can hold an IC number."""
    assert isinstance(error, RequestValidationError)
    problems = [{"field": e["loc"][-1], "problem": e["msg"]} for e in error.errors()]
    return JSONResponse({"detail": problems}, 422)


def database_failed(request: Request, error: Exception) -> JSONResponse:
    logger.error("database error: %s", type(error).__name__)
    return JSONResponse({"detail": "The database is not ready"}, 503)


def create_app() -> FastAPI:
    app = FastAPI(title="Strata OPS Copilot")
    app.state.secret = check_secret(os.environ.get("API_TOKEN_SECRET"))
    app.state.provider = provider_from_env()
    app.add_exception_handler(RequestValidationError, wrong_request)
    app.add_exception_handler(psycopg.Error, database_failed)
    app.post("/ask")(ask)
    return app
