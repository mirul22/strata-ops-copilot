from dataclasses import dataclass
from functools import cache

import psycopg
from fastembed import TextEmbedding

from rag.index import MODEL
from rag.store import vector_literal

SEARCH = """
SELECT file, building, doc_type, coalesce(date::text, ''), section, page, content,
       1 - (embedding <=> %(v)s::vector) AS score
FROM doc_chunks
WHERE %(b)s::text IS NULL OR building = %(b)s
ORDER BY embedding <=> %(v)s::vector
LIMIT %(k)s
"""


@dataclass(frozen=True)
class Hit:
    file: str
    building: str
    doc_type: str
    date: str
    section: str
    page: int
    content: str
    score: float


@cache
def embedder() -> TextEmbedding:
    return TextEmbedding(MODEL)


def embed_query(text: str) -> list[float]:
    return [float(x) for x in next(iter(embedder().query_embed(text)))]


def retrieve(
    conn: psycopg.Connection,
    vector: list[float],
    k: int = 5,
    building: str | None = None,
) -> list[Hit]:
    params = {"v": vector_literal(vector), "b": building, "k": k}
    return [Hit(*row) for row in conn.execute(SEARCH, params)]
