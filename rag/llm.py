import os
import re
import time
from dataclasses import dataclass
from typing import Protocol

import httpx
from pydantic import BaseModel

OPENAI_URL = "https://api.openai.com/v1/chat/completions"
TIMEOUT_SECONDS = 60.0
FORM_TIMEOUT_SECONDS = 30.0
MOCK_WORDS = 40
# Marks a message that holds only a question, with no passages.
QUESTION_PREFIX = "Question to translate: "


@dataclass(frozen=True)
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    latency_ms: int


class Provider(Protocol):
    name: str

    def complete(self, system: str, user: str) -> Completion: ...


class MockProvider:
    """Answers with the start of passage [1], and translates nothing, so tests and
    a clean clone need no API key and give the same output every time."""

    name = "mock"
    FIRST_PASSAGE = re.compile(r"^\[1\] .*\n(.+)$", re.MULTILINE)

    def complete(self, system: str, user: str) -> Completion:
        match = self.FIRST_PASSAGE.search(user)
        if user.startswith(QUESTION_PREFIX):
            text = user.removeprefix(QUESTION_PREFIX)
        elif not match:
            text = "I could not find this in the documents."
        else:
            text = " ".join(match.group(1).split()[:MOCK_WORDS]) + " [1]"
        return Completion(text, len(user.split()), len(text.split()), 0)


class OpenAIProvider:
    name = "openai"

    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model = model

    def complete(self, system: str, user: str) -> Completion:
        return self.send(system, user, {}, TIMEOUT_SECONDS)

    def fill_form(
        self, system: str, user: str, form: type[BaseModel], max_output_tokens: int
    ) -> Completion:
        """The reply is JSON in the shape of `form`. It can still be cut off or empty,
        so the caller must check it. The token limit includes hidden reasoning."""
        schema = {
            "name": form.__name__,
            "strict": True,
            "schema": form.model_json_schema(),
        }
        options = {
            "response_format": {"type": "json_schema", "json_schema": schema},
            "max_completion_tokens": max_output_tokens,
        }
        return self.send(system, user, options, FORM_TIMEOUT_SECONDS)

    def send(
        self, system: str, user: str, options: dict[str, object], timeout: float
    ) -> Completion:
        start = time.perf_counter()
        response = httpx.post(
            OPENAI_URL,
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                **options,
            },
            timeout=timeout,
        )
        if response.is_error:
            raise RuntimeError(
                f"OpenAI returned {response.status_code}: {error_message(response)}"
            )
        body = response.json()
        usage = body.get("usage", {})
        return Completion(
            text=body["choices"][0]["message"]["content"] or "",
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
            latency_ms=round((time.perf_counter() - start) * 1000),
        )


def error_message(response: httpx.Response) -> str:
    try:
        return str(response.json()["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return response.text[:300]


def provider_from_env() -> Provider:
    name = os.environ.get("LLM_PROVIDER", "mock")
    if name == "mock":
        return MockProvider()
    if name != "openai":
        raise SystemExit(f"LLM_PROVIDER must be mock or openai, not {name!r}.")
    api_key = os.environ.get("OPENAI_API_KEY")
    model = os.environ.get("OPENAI_MODEL")
    if not api_key or not model:
        raise SystemExit("Set OPENAI_API_KEY and OPENAI_MODEL in .env to use openai.")
    return OpenAIProvider(api_key, model)
