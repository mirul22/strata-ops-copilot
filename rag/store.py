import os
from collections.abc import Sequence

import psycopg
from psycopg import sql

from rag.chunk import Chunk
from rag.embedding import DEFAULT, Embedding

EXTENSION = "CREATE EXTENSION IF NOT EXISTS vector"
SCHEMA = """
CREATE TABLE IF NOT EXISTS {table} (
    id text PRIMARY KEY,
    file text NOT NULL,
    building text NOT NULL,
    doc_type text NOT NULL,
    date date,
    section text NOT NULL,
    page int NOT NULL,
    content text NOT NULL,
    embedding vector({dims}) NOT NULL
)
"""
INSERT = """
INSERT INTO {table}
    (id, file, building, doc_type, date, section, page, content, embedding)
VALUES (%s, %s, %s, %s, NULLIF(%s, '')::date, %s, %s, %s, %s::vector)
"""


def connect() -> psycopg.Connection:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL is not set. See .env.example.")
    return psycopg.connect(url)


def vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(str(x) for x in vector) + "]"


def create_table(embedding: Embedding) -> sql.Composed:
    return sql.SQL(SCHEMA).format(
        table=sql.Identifier(embedding.table), dims=sql.Literal(embedding.dims)
    )


def replace_chunks(
    conn: psycopg.Connection,
    chunks: list[Chunk],
    vectors: list[Sequence[float]],
    embedding: Embedding = DEFAULT,
) -> None:
    """Swap the whole table in one transaction so a rerun gives the same rows."""
    rows = [
        (
            f"{c.meta.file}#{c.index}",
            c.meta.file,
            c.meta.building,
            c.meta.doc_type,
            c.meta.date,
            c.section,
            c.page,
            c.text,
            vector_literal(v),
        )
        for c, v in zip(chunks, vectors, strict=True)
    ]
    table = sql.Identifier(embedding.table)
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(EXTENSION)
        cur.execute(create_table(embedding))
        cur.execute(sql.SQL("DELETE FROM {}").format(table))
        cur.executemany(sql.SQL(INSERT).format(table=table), rows)
