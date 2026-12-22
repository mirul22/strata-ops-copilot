"""Who is calling, for every request."""

import logging
from collections.abc import Iterator
from typing import Annotated

import psycopg
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from agent.store import role_of
from rag.store import connect
from services.api.tokens import InvalidToken, User, read_token

logger = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)


def database() -> Iterator[psycopg.Connection]:
    with connect() as conn:
        # Each step commits by itself, as in the agent's commands.
        conn.autocommit = True
        yield conn


Database = Annotated[psycopg.Connection, Depends(database)]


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
    conn: Database,
) -> User:
    """The role is compared with the users table on every request, so someone who was
    removed or changed is stopped before the token expires."""
    if role_of(conn, user.user_id) != user.role:
        raise not_signed_in("role does not match the users table")
    return user


def not_signed_in(why: str) -> HTTPException:
    logger.warning("token refused: %s", why)
    return HTTPException(401, "Not signed in", {"WWW-Authenticate": "Bearer"})


CurrentUser = Annotated[User, Depends(current_user)]


def manager(user: CurrentUser) -> User:
    if user.role != "manager":
        raise HTTPException(403, "Only a manager can do this")
    return user
