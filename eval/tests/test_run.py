from pathlib import Path

import pytest

from eval import run as runner
from eval.run import main, rewrite_line
from rag.llm import Completion, MockProvider
from rag.retrieve import Hit


class Translator(MockProvider):
    def complete(self, system: str, user: str) -> Completion:
        return Completion("What are the pool hours?", 100, 20, 700)


@pytest.fixture
def searched(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Records each search text, and answers without a database or a model."""
    texts: list[str] = []

    class Connection:
        def __enter__(self) -> None: ...
        def __exit__(self, *args: object) -> None: ...

    def embed(text: str) -> list[float]:
        texts.append(text)
        return []

    def search(*args: object) -> list[Hit]:
        return [Hit("a.pdf", "MER", "house_rules", "", "1. A", 1, "text", 0.9)]

    monkeypatch.setattr(runner, "connect", Connection)
    monkeypatch.setattr(runner, "embed_query", embed)
    monkeypatch.setattr(runner, "retrieve", search)
    return texts


def test_llm_answers_are_always_searched_with_a_translation(
    searched: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(runner, "provider_from_env", Translator)
    monkeypatch.setattr(runner, "new_result_path", lambda label: tmp_path / "x.json")
    main(["--label", "x", "--answer", "llm", "--questions", "malay"])
    assert set(searched[1:]) == {"What are the pool hours?"}


def test_run_searches_with_the_translated_question(searched: list[str]) -> None:
    results = runner.run(5, None, "malay", translator=Translator())
    assert set(searched[1:]) == {"What are the pool hours?"}
    assert results[0].search_text == "What are the pool hours?"


def test_run_saves_what_the_translation_cost(searched: list[str]) -> None:
    result = runner.run(5, None, "malay", translator=Translator())[0]
    tokens = (result.rewrite_input_tokens, result.rewrite_output_tokens)
    assert (tokens, result.rewrite_ms) == ((100, 20), 700)


def test_run_without_translation_searches_with_the_question(
    searched: list[str],
) -> None:
    results = runner.run(5, None, "malay")
    assert "Pukul berapa kolam renang" in searched[1]
    assert results[0].search_text == ""


def test_rewrite_line_adds_tokens_and_shows_the_time(searched: list[str]) -> None:
    results = runner.run(5, None, "malay", translator=Translator())
    line = rewrite_line(results)
    assert "1500 tokens in, 300 out" in line
    assert "median 700 ms" in line


def test_run_searches_an_english_question_as_it_was_asked(searched: list[str]) -> None:
    results = runner.run(5, None, "english", translator=Translator())
    assert (
        searched[1] == "What are the swimming pool opening hours at Residensi Meranti?"
    )
    assert (results[0].search_text, results[0].rewrite_ms) == ("", 0)


def test_rewrite_line_counts_only_translated_questions(searched: list[str]) -> None:
    results = runner.run(5, None, "english", translator=Translator())
    # Q27 is the one English question with a Malay sentence in it.
    assert "1 of 43 questions" in rewrite_line(results)


def test_rewrite_line_with_nothing_translated(searched: list[str]) -> None:
    assert "0 of 15 questions" in rewrite_line(runner.run(5, None, "malay"))
