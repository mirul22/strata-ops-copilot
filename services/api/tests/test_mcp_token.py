import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import jwt
import pytest

from services.api.__main__ import main
from services.api.tests.conftest import SECRET
from services.api.tokens import InvalidToken, User, make_mcp_token, read_token

MCP_SECRET = secrets.token_urlsafe(32)


@pytest.fixture
def residents(out_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("API_TOKEN_SECRET", SECRET)
    monkeypatch.setenv("MCP_TOKEN_SECRET", MCP_SECRET)
    return out_dir / "residents.csv"


def printed(capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    token = capsys.readouterr().out.strip().splitlines()[-1]
    claims: dict[str, Any] = jwt.decode(
        token, MCP_SECRET, algorithms=["HS256"], audience="strata-mcp"
    )
    return claims


@pytest.mark.parametrize(
    ("user", "units"),
    [
        ("R0495", ["CEM/B-03-04"]),
        ("R0030", ["CEM/B-09-05", "MER/A-04-02"]),
        ("MGR01", []),
    ],
)
def test_token_lists_the_units_from_the_resident_list(
    residents: Path, capsys: pytest.CaptureFixture[str], user: str, units: list[str]
) -> None:
    main(["mcp-token", user], residents)
    claims = printed(capsys)
    assert (claims["sub"], claims["units"]) == (user, units)


def test_token_lasts_5_minutes(
    residents: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["mcp-token", "MGR01"], residents)
    claims = printed(capsys)
    assert claims["exp"] - claims["iat"] == 300


def test_unknown_user_gets_no_token(residents: Path) -> None:
    with pytest.raises(SystemExit, match="no user R9999"):
        main(["mcp-token", "R9999"], residents)


def test_both_servers_with_one_secret_is_refused(
    residents: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MCP_TOKEN_SECRET", SECRET)
    with pytest.raises(SystemExit, match="must not be the same"):
        main(["mcp-token", "MGR01"], residents)


def test_api_refuses_a_token_made_for_the_mcp_server() -> None:
    user = User(user_id="MGR01", role="manager")
    # The same secret, so that only the audience can stop it.
    token = make_mcp_token(user, [], SECRET, datetime.now(UTC) - timedelta(seconds=1))
    with pytest.raises(InvalidToken, match="InvalidAudienceError"):
        read_token(token, SECRET)
