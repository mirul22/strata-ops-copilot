from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from rag.llm import MockProvider, OpenAIProvider, provider_from_env


def test_mock_answers_from_first_passage() -> None:
    prompt = (
        "Passages:\n\n[1] a.pdf, 1. Pool, dated 2024-03-01\nOpen 7 am.\n\nQuestion: q"
    )
    assert MockProvider().complete("system", prompt).text == "Open 7 am. [1]"


def test_mock_refuses_without_passages() -> None:
    text = MockProvider().complete("system", "Question: q").text
    assert text == "I could not find this in the documents."


def test_provider_defaults_to_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert isinstance(provider_from_env(), MockProvider)


def test_openai_needs_key_and_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o-mini")
    with pytest.raises(SystemExit, match="OPENAI_API_KEY"):
        provider_from_env()


def test_openai_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-4o-mini")
    provider = provider_from_env()
    assert isinstance(provider, OpenAIProvider)
    assert provider.model == "gpt-4o-mini"


def test_unknown_provider_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    with pytest.raises(SystemExit, match="mock or openai"):
        provider_from_env()


def test_openai_error_shows_message(monkeypatch: pytest.MonkeyPatch) -> None:
    error = {"error": {"message": "The model `x` does not exist"}}

    def post(url: str, **kwargs: object) -> httpx.Response:
        return httpx.Response(404, json=error, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    with pytest.raises(RuntimeError, match="404: The model `x` does not exist"):
        OpenAIProvider("test-key", "x").complete("system", "user")


class Form(BaseModel):
    answer: str


def test_openai_form_sends_the_schema_and_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: dict[str, Any] = {}

    def post(url: str, **kwargs: Any) -> httpx.Response:
        sent.update(kwargs)
        body = {"choices": [{"message": {"content": '{"answer": "a"}'}}]}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    reply = OpenAIProvider("test-key", "x").fill_form("system", "user", Form, 500)
    assert reply.text == '{"answer": "a"}'
    assert sent["timeout"] == 30.0
    assert sent["json"]["max_completion_tokens"] == 500
    schema = sent["json"]["response_format"]["json_schema"]
    assert (schema["strict"], schema["schema"]["required"]) == (True, ["answer"])


def test_openai_form_the_model_declined_is_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def post(url: str, **kwargs: object) -> httpx.Response:
        message = {"content": None, "refusal": "I can't help with that"}
        body = {"choices": [{"message": message}]}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    reply = OpenAIProvider("test-key", "x").fill_form("system", "user", Form, 500)
    assert reply.text == ""
