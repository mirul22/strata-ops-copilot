from dataclasses import dataclass
from functools import cache

import psycopg
from fastembed import TextEmbedding
from psycopg import sql

from rag.embedding import DEFAULT, Embedding
from rag.store import vector_literal

SEARCH = """
SELECT file, building, doc_type, coalesce(date::text, ''), section, page, content,
       1 - (embedding <=> %(v)s::vector) AS score
FROM {table}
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
def embedder(model: str) -> TextEmbedding:
    return TextEmbedding(model)


def embed_query(text: str, embedding: Embedding = DEFAULT) -> list[float]:
    return [float(x) for x in next(iter(embedder(embedding.model).query_embed(text)))]


def retrieve(
    conn: psycopg.Connection,
    vector: list[float],
    k: int = 5,
    building: str | None = None,
    embedding: Embedding = DEFAULT,
) -> list[Hit]:
    params = {"v": vector_literal(vector), "b": building, "k": k}
    search = sql.SQL(SEARCH).format(table=sql.Identifier(embedding.table))
    return [Hit(*row) for row in conn.execute(search, params)]
