from typing import cast

import psycopg
import pytest

from rag import ask
from rag.llm import MockProvider
from rag.tests.test_llm_answer import hit
from rag.translate import Translation


def test_search_uses_the_translation_and_the_building(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    searched: list[object] = []

    def embed(text: str) -> list[float]:
        searched.append(text)
        return [0.0]

    def retrieve(conn: object, vector: object, k: int, building: str) -> list[object]:
        searched.append((k, building))
        return [hit()]

    monkeypatch.setattr(ask, "embed_query", embed)
    monkeypatch.setattr(ask, "retrieve", retrieve)
    monkeypatch.setattr(ask, "translate", lambda q, p: Translation("In English", None))
    conn = cast(psycopg.Connection, None)
    ask.answer_question(conn, "Boleh renovate hari Ahad?", MockProvider(), "MER")
    assert searched == ["In English", (5, "MER")]
