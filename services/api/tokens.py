import os
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from pydantic import BaseModel, ConfigDict, ValidationError

ALGORITHM = "HS256"
AUDIENCE = "strata-api"
LIFETIME = timedelta(minutes=15)
MCP_AUDIENCE = "strata-mcp"
# The MCP server also refuses a token older than this.
MCP_LIFETIME = timedelta(minutes=5)
# HS256 needs a secret at least as long as its hash (RFC 7518).
MIN_SECRET_BYTES = 32
CLAIMS = ["sub", "role", "aud", "iat", "exp"]


class User(BaseModel):
    model_config = ConfigDict(frozen=True)

    user_id: str
    role: Literal["manager", "resident"]


class InvalidToken(Exception):
    """Holds only the kind of problem, so it can be logged."""


def make_token(user: User, secret: str, now: datetime | None = None) -> str:
    return sign(user, AUDIENCE, LIFETIME, secret, now)


def make_mcp_token(
    user: User, units: list[str], secret: str, now: datetime | None = None
) -> str:
    """For the MCP server only. It has no user list, so the units go in the token."""
    return sign(user, MCP_AUDIENCE, MCP_LIFETIME, secret, now, units=units)


def sign(
    user: User,
    audience: str,
    lifetime: timedelta,
    secret: str,
    now: datetime | None,
    **more: list[str],
) -> str:
    issued = now or datetime.now(UTC)
    claims = {
        "sub": user.user_id,
        "role": user.role,
        "aud": audience,
        "iat": issued,
        "exp": issued + lifetime,
        **more,
    }
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def read_token(token: str, secret: str) -> User:
    try:
        claims = jwt.decode(
            token,
            secret,
            # Fixed here, because the token's own header could name "none".
            algorithms=[ALGORITHM],
            audience=AUDIENCE,
            options={"require": CLAIMS, "strict_aud": True},
        )
        return User(user_id=claims["sub"], role=claims["role"])
    except (jwt.InvalidTokenError, ValidationError) as error:
        raise InvalidToken(type(error).__name__) from None


def check_secret(secret: str | None, name: str = "API_TOKEN_SECRET") -> str:
    if not secret or len(secret.encode()) < MIN_SECRET_BYTES:
        raise SystemExit(
            f"Set {name} in .env to at least {MIN_SECRET_BYTES} characters."
        )
    return secret


def mcp_secret() -> str:
    name = "MCP_TOKEN_SECRET"
    secret = check_secret(os.environ.get(name), name)
    if secret == os.environ.get("API_TOKEN_SECRET"):
        # The MCP server could then make tokens for the API.
        raise SystemExit(f"{name} must not be the same as API_TOKEN_SECRET.")
    return secret
