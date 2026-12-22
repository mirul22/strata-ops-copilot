import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from rag.llm import Completion, MockProvider
from services.api.app import create_app
from services.api.tests.conftest import SECRET
from services.api.tokens import User, make_token

Login = Callable[[str, str], dict[str, str]]
SUNDAY = {"question": "Can I renovate on Sunday?", "building": "MER"}


@pytest.mark.parametrize("user", [("MGR01", "manager"), ("R0001", "resident")])
def test_both_roles_get_a_cited_answer(
    client: TestClient, login: Login, user: tuple[str, str]
) -> None:
    reply = client.post("/ask", json=SUNDAY, headers=login(*user))
    assert reply.status_code == 200
    assert "not allowed on Sunday. [1]" in reply.json()["answer"]
    assert "Sources:" in reply.json()["answer"]


def refused(client: TestClient, headers: dict[str, str]) -> None:
    reply = client.post("/ask", json=SUNDAY, headers=headers)
    assert reply.status_code == 401
    assert reply.json() == {"detail": "Not signed in"}
    assert reply.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "headers", [{}, {"Authorization": "Bearer abc"}, {"Authorization": "Basic abc"}]
)
def test_request_without_a_valid_token_is_refused(
    client: TestClient, headers: dict[str, str]
) -> None:
    refused(client, headers)


def test_expired_token_is_refused(client: TestClient) -> None:
    user = User(user_id="MGR01", role="manager")
    token = make_token(user, SECRET, datetime.now(UTC) - timedelta(hours=1))
    refused(client, {"Authorization": f"Bearer {token}"})


def test_resident_with_a_manager_token_is_refused(
    client: TestClient, login: Login
) -> None:
    refused(client, login("R0001", "manager"))


def test_removed_user_is_refused_before_the_token_expires(
    client: TestClient, login: Login, conn: psycopg.Connection
) -> None:
    headers = login("R0001", "resident")
    assert client.post("/ask", json=SUNDAY, headers=headers).status_code == 200
    conn.execute("DELETE FROM users WHERE user_id = 'R0001'")
    refused(client, headers)


def test_bad_token_never_reaches_the_database(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@localhost:1/none")
    refused(client, {"Authorization": "Bearer abc"})


@pytest.mark.parametrize(
    "change",
    [
        {"question": ""},
        {"question": "x" * 501},
        {"building": "XYZ"},
        {"user_id": "MGR01"},
        {"role": "manager"},
    ],
)
def test_wrong_request_is_refused(
    client: TestClient, login: Login, change: dict[str, str]
) -> None:
    reply = client.post(
        "/ask", json=SUNDAY | change, headers=login("R0001", "resident")
    )
    assert reply.status_code == 422


def test_wrong_request_does_not_repeat_what_was_sent(
    client: TestClient, login: Login
) -> None:
    body = SUNDAY | {"question": "IC 900101-14-5678 " + "x" * 500}
    reply = client.post("/ask", json=body, headers=login("R0001", "resident"))
    assert "900101" not in reply.text


def test_ic_and_phone_numbers_do_not_reach_the_model(
    client: TestClient, login: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    prompts: list[str] = []
    original = MockProvider.complete

    def keep(self: MockProvider, system: str, user: str) -> Completion:
        prompts.append(user)
        return original(self, system, user)

    monkeypatch.setattr(MockProvider, "complete", keep)
    question = "IC saya 900101-14-5678, tel 012-345 6789. Boleh renovate hari Ahad?"
    body = SUNDAY | {"question": question}
    reply = client.post("/ask", json=body, headers=login("R0001", "resident"))
    assert reply.status_code == 200
    assert len(prompts) == 2
    assert not [p for p in prompts if "900101" in p or "345 6789" in p]


def test_model_error_is_reported_without_its_text(
    client: TestClient,
    login: Login,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail(self: MockProvider, system: str, user: str) -> Completion:
        raise RuntimeError("OpenAI returned 401: key sk-abc")

    monkeypatch.setattr(MockProvider, "complete", fail)
    reply = client.post("/ask", json=SUNDAY, headers=login("MGR01", "manager"))
    assert (reply.status_code, reply.json()) == (
        502,
        {"detail": "The model could not be reached"},
    )
    assert "sk-abc" not in caplog.text


def test_missing_tables_are_reported(
    client: TestClient, login: Login, conn: psycopg.Connection
) -> None:
    conn.execute("DROP TABLE users")
    reply = client.post("/ask", json=SUNDAY, headers=login("MGR01", "manager"))
    assert reply.status_code == 503


def test_logs_and_replies_hold_no_token_or_secret(
    client: TestClient, login: Login, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    text = ""
    tokens = []
    for user in [("MGR01", "manager"), ("R0001", "manager"), ("R9999", "resident")]:
        headers = login(*user)
        tokens.append(headers["Authorization"].removeprefix("Bearer "))
        text += client.post("/ask", json=SUNDAY, headers=headers).text
    text += caplog.text
    assert "token refused" in text
    assert SECRET not in text
    assert not [t for t in tokens if t in text]


def test_api_does_not_start_without_a_secret(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("API_TOKEN_SECRET")
    with pytest.raises(SystemExit, match="API_TOKEN_SECRET"):
        create_app()
