import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.pms.app import create_app

# New for each test run, so no key is ever written in the code.
KEY = secrets.token_urlsafe(32)


@pytest.fixture
def files(messages: Path) -> Path:
    """Every file that `python -m ingest` writes, made from the seeds."""
    return messages.parent


@pytest.fixture
def stranger(files: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """A caller that sends no service key."""
    monkeypatch.setenv("PMS_API_KEY", KEY)
    return TestClient(create_app(files))


@pytest.fixture
def client(stranger: TestClient) -> TestClient:
    stranger.headers["X-API-Key"] = KEY
    return stranger
