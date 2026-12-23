import secrets
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rag.retrieve import Hit
from services.api.app import create_app
from services.api.tokens import User, make_token

# New for each test run, so no key is ever written in the code.
SECRET = secrets.token_urlsafe(32)
MCP_SECRET = secrets.token_urlsafe(32)


@pytest.fixture
def client(out_dir: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """The API on the test database, with the mock model and one passage found, so no
    embedding model is needed."""
    monkeypatch.setenv("API_TOKEN_SECRET", SECRET)
    monkeypatch.setenv("MCP_TOKEN_SECRET", MCP_SECRET)
    # Nothing listens here, so no test can reach a server that is really running.
    monkeypatch.setenv("MCP_URL", "http://127.0.0.1:1/mcp")
    monkeypatch.setattr("rag.ask.embed_query", lambda text: [0.0])
    monkeypatch.setattr("rag.ask.retrieve", lambda *args: [PASSAGE])
    return TestClient(create_app(out_dir / "messages.jsonl", out_dir / "residents.csv"))


@pytest.fixture
def login() -> Callable[[str, str], dict[str, str]]:
    def headers(user_id: str, role: str) -> dict[str, str]:
        user = User.model_validate({"user_id": user_id, "role": role})
        return {"Authorization": f"Bearer {make_token(user, SECRET)}"}

    return headers


PASSAGE = Hit(
    file="house_rules_meranti.pdf",
    building="MER",
    doc_type="house_rules",
    date="2025-01-01",
    section="Renovation",
    page=1,
    content="Renovation works are not allowed on Sunday.",
    score=0.9,
)
