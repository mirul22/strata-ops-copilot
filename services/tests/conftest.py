"""The real MCP server in Node, asking the real property API in Python."""

import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn

from services.pms.app import create_app

SERVER = Path(__file__).parents[1] / "mcp-server"
SECRET = secrets.token_urlsafe(32)
KEY = secrets.token_urlsafe(32)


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
