"""The real MCP server in Node, asking the real property API in Python."""

import json
import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn

from ingest.csv_io import read_rows
from services.api.tokens import User, make_mcp_token
from services.api.units import units_of
from services.pms.app import create_app
from services.pms.data import Records, load

SERVER = Path(__file__).parents[1] / "mcp-server"
SECRET = secrets.token_urlsafe(32)
KEY = secrets.token_urlsafe(32)

Ask = Callable[[str, str], dict[str, Any]]


def free_port() -> int:
    with socket.create_server(("127.0.0.1", 0)) as server:
        return int(server.getsockname()[1])


def wait_for(port: int) -> None:
    for _ in range(100):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.1)
    raise AssertionError(f"nothing answers on port {port}")


@pytest.fixture(scope="module")
def files(messages: Path) -> Path:
    return messages.parent


@pytest.fixture(scope="module")
def office_url(files: Path) -> Iterator[str]:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PMS_API_KEY", KEY)
        app = create_app(files)
    port = free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run)
    thread.start()
    wait_for(port)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(scope="module")
def mcp_url(office_url: str) -> Iterator[str]:
    node = shutil.which("node")
    if node is None or not (SERVER / "node_modules").exists():
        pytest.skip("run npm ci in services/mcp-server first")
    port = free_port()
    settings = {"MCP_TOKEN_SECRET": SECRET, "PMS_API_KEY": KEY, "PMS_URL": office_url}
    process = subprocess.Popen(
        [node, str(SERVER / "src" / "server.ts"), "--port", str(port)],
        env=os.environ | settings,
        stderr=subprocess.DEVNULL,
    )
    try:
        wait_for(port)
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        process.kill()
        process.wait()


@pytest.fixture
def ask_as(mcp_url: str) -> Iterator[Callable[[User, list[str]], Ask]]:
    with httpx.Client(timeout=10) as client:

        def signed_in(user: User, units: list[str]) -> Ask:
            headers = {
                "Authorization": f"Bearer {make_mcp_token(user, units, SECRET)}",
                "Accept": "application/json, text/event-stream",
            }

            def ask(building: str, unit_id: str) -> dict[str, Any]:
                arguments = {"building": building, "unit_id": unit_id}
                params = {"name": "get_unit_arrears", "arguments": arguments}
                call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call"}
                reply = client.post(
                    mcp_url, json=call | {"params": params}, headers=headers
                )
                return result_of(reply)

            return ask

        yield signed_in


def result_of(reply: httpx.Response) -> dict[str, Any]:
    """The server may answer as an event stream, with the JSON after `data:`."""
    assert reply.status_code == 200, reply.text
    text = reply.text
    if reply.headers["content-type"].startswith("text/event-stream"):
        text = next(
            line.removeprefix("data:")
            for line in text.splitlines()
            if line.startswith("data:") and "result" in line
        )
    result: dict[str, Any] = json.loads(text)["result"]
    return result


@pytest.fixture(scope="module")
def records(files: Path) -> Records:
    return load(files)


def test_manager_gets_the_same_arrears_for_every_unit(
    ask_as: Callable[[User, list[str]], Ask], records: Records
) -> None:
    ask = ask_as(User(user_id="MGR01", role="manager"), [])
    assert len(records.units) == 620
    for unit in records.units:
        expected = records.arrears(unit).model_dump(mode="json")
        assert ask(*unit)["structuredContent"] == expected


def test_every_resident_sees_their_own_units_and_not_the_next(
    ask_as: Callable[[User, list[str]], Ask], records: Records, files: Path
) -> None:
    every = sorted(records.units)
    residents = {row["resident_id"] for row in read_rows(files / "residents.csv")}
    assert len(residents) == 760
    for resident in residents:
        own = [
            (building, unit_id)
            for building, unit_id in (
                name.split("/") for name in units_of(resident, files / "residents.csv")
            )
        ]
        ask = ask_as(
            User(user_id=resident, role="resident"), ["/".join(unit) for unit in own]
        )
        for unit in own:
            assert ask(*unit)["structuredContent"]["unit_id"] == unit[1]
        after = (every.index(own[0]) + 1) % len(every)
        neighbour = next(u for u in every[after:] + every if u not in own)
        assert ask(*neighbour)["isError"] is True


def test_reply_names_no_resident(
    ask_as: Callable[[User, list[str]], Ask], records: Records, files: Path
) -> None:
    ask = ask_as(User(user_id="MGR01", role="manager"), [])
    rows = read_rows(files / "residents.csv")[:100]
    for row in rows:
        reply = json.dumps(ask(row["building"], row["unit_id"]))
        for field in ("resident_id", "name", "ic_number", "phone"):
            assert not row[field] or row[field] not in reply
