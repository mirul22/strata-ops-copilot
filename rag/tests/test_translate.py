import pytest

from rag.llm import Completion, MockProvider
from rag.translate import translate


class FakeProvider:
    name = "fake"

    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.sent = ""

    def complete(self, system: str, user: str) -> Completion:
        self.sent = user
        return Completion(self.reply, 10, 5, 100)


def test_translate_returns_the_models_question_without_spaces_around_it() -> None:
    result = translate("Kolam renang tutup bila?", FakeProvider(" Pool closing? \n"))
    assert result.text == "Pool closing?"
    assert result.completion
    assert result.completion.input_tokens == 10


def test_translate_redacts_ic_and_phone_before_the_call() -> None:
    provider = FakeProvider("x")
    translate("IC saya 900101-14-5678, tel 012-345 6789, yuran brp?", provider)
    assert "900101" not in provider.sent
    assert "345 6789" not in provider.sent
    assert "[IC]" in provider.sent
    assert "[PHONE]" in provider.sent


@pytest.mark.parametrize("reply", ["", "  \n", "word " * 100])
def test_translate_keeps_the_question_when_the_reply_is_unusable(reply: str) -> None:
    question = "Yuran berapa?"
    assert translate(question, FakeProvider(reply)).text == question


def test_translate_fallback_is_redacted_too() -> None:
    result = translate("tel 012-345 6789, yuran brp?", FakeProvider(""))
    assert "[PHONE]" in result.text


def test_mock_returns_the_question_unchanged() -> None:
    assert translate("Yuran berapa?", MockProvider()).text == "Yuran berapa?"


def test_plain_english_question_is_not_sent() -> None:
    provider = FakeProvider("something else")
    result = translate("What are the gym hours?", provider)
    assert result.text == "What are the gym hours?"
    assert result.completion is None
    assert provider.sent == ""
