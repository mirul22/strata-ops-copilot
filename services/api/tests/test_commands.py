import socket

import psycopg
import pytest

from services.api.__main__ import main
from services.api.tests.conftest import MCP_SECRET, SECRET
from services.api.tokens import User, read_token


@pytest.fixture(autouse=True)
def settings(
    conn: psycopg.Connection, url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("API_TOKEN_SECRET", SECRET)
    monkeypatch.setenv("MCP_TOKEN_SECRET", MCP_SECRET)


def test_token_has_the_role_from_the_users_table(
    capsys: pytest.CaptureFixture[str],
) -> None:
    main(["token", "MGR01"])
    user = read_token(capsys.readouterr().out.strip(), SECRET)
    assert user == User(user_id="MGR01", role="manager")


def test_unknown_user_gets_no_token() -> None:
    with pytest.raises(SystemExit, match="no user R9999"):
        main(["token", "R9999"])


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    calls: list[dict[str, object]] = []
    monkeypatch.setattr("uvicorn.run", lambda app, **options: calls.append(options))
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    return calls


def free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as server:
        return int(server.getsockname()[1])


def test_server_listens_on_this_computer_only(started: list[dict[str, object]]) -> None:
    port = free_port()
    main(["serve", "--port", str(port)])
    assert started == [{"host": "127.0.0.1", "port": port}]


def test_default_port_is_8010(
    started: list[dict[str, object]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("services.server.port_in_use", lambda port: False)
    main(["serve"])
    assert started == [{"host": "127.0.0.1", "port": 8010}]


def test_port_in_use_is_reported(started: list[dict[str, object]]) -> None:
    with socket.create_server(("127.0.0.1", 0)) as other:
        port = other.getsockname()[1]
        with pytest.raises(SystemExit, match=f"Port {port} is already used"):
            main(["serve", "--port", str(port)])
    assert started == []
