from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest

from services.api.tokens import (
    AUDIENCE,
    InvalidToken,
    User,
    check_secret,
    make_token,
    read_token,
)

SECRET = "s" * 32
MANAGER = User(user_id="MGR01", role="manager")


def claims(**change: Any) -> dict[str, Any]:
    now = datetime.now(UTC)
    good = {
        "sub": "MGR01",
        "role": "manager",
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=1),
    }
    return good | change


def signed(content: dict[str, Any], secret: str = SECRET) -> str:
    return jwt.encode(content, secret, algorithm="HS256")


def test_token_gives_back_the_user() -> None:
    assert read_token(make_token(MANAGER, SECRET), SECRET) == MANAGER


def test_token_lasts_15_minutes() -> None:
    start = datetime.now(UTC)
    old = make_token(MANAGER, SECRET, start - timedelta(minutes=14, seconds=50))
    assert read_token(old, SECRET) == MANAGER
    expired = make_token(MANAGER, SECRET, start - timedelta(minutes=15, seconds=1))
    with pytest.raises(InvalidToken, match="ExpiredSignatureError"):
        read_token(expired, SECRET)


def test_token_signed_with_another_secret_is_refused() -> None:
    with pytest.raises(InvalidToken, match="InvalidSignatureError"):
        read_token(signed(claims(), "x" * 32), SECRET)


def test_token_with_no_signature_is_refused() -> None:
    unsigned = jwt.encode(claims(), None, algorithm="none")
    with pytest.raises(InvalidToken):
        read_token(unsigned, SECRET)


def test_changed_token_is_refused() -> None:
    resident = signed(claims(sub="R0001", role="resident"))
    head, _, signature = resident.split(".")
    body = signed(claims()).split(".")[1]
    with pytest.raises(InvalidToken, match="InvalidSignatureError"):
        read_token(f"{head}.{body}.{signature}", SECRET)


def test_another_algorithm_is_refused() -> None:
    token = jwt.encode(claims(), "s" * 64, algorithm="HS512")
    with pytest.raises(InvalidToken, match="InvalidAlgorithmError"):
        read_token(token, "s" * 64)


@pytest.mark.parametrize("audience", ["strata-mcp", [AUDIENCE, "strata-mcp"]])
def test_token_for_another_server_is_refused(audience: str | list[str]) -> None:
    with pytest.raises(InvalidToken, match="InvalidAudienceError"):
        read_token(signed(claims(aud=audience)), SECRET)


@pytest.mark.parametrize("name", ["sub", "role", "aud", "iat", "exp"])
def test_missing_claim_is_refused(name: str) -> None:
    content = claims()
    del content[name]
    with pytest.raises(InvalidToken, match="MissingRequiredClaimError"):
        read_token(signed(content), SECRET)


def test_unknown_role_is_refused() -> None:
    with pytest.raises(InvalidToken):
        read_token(signed(claims(role="admin")), SECRET)


@pytest.mark.parametrize("token", ["", "abc", "a.b.c"])
def test_text_that_is_not_a_token_is_refused(token: str) -> None:
    with pytest.raises(InvalidToken):
        read_token(token, SECRET)


@pytest.mark.parametrize("secret", [None, "", "s" * 31])
def test_missing_or_short_secret_stops_the_api(secret: str | None) -> None:
    with pytest.raises(SystemExit, match="API_TOKEN_SECRET"):
        check_secret(secret)
