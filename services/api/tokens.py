from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from pydantic import BaseModel, ConfigDict, ValidationError

ALGORITHM = "HS256"
AUDIENCE = "strata-api"
LIFETIME = timedelta(minutes=15)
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
    issued = now or datetime.now(UTC)
    claims = {
        "sub": user.user_id,
        "role": user.role,
        "aud": AUDIENCE,
        "iat": issued,
        "exp": issued + LIFETIME,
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
