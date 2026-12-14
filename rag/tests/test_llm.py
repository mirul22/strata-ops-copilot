import httpx
import pytest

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
