from rag.answer import THRESHOLD
from rag.embedding import DEFAULT, EMBEDDINGS
from rag.store import create_table


def test_default_embedding_is_unchanged() -> None:
    assert DEFAULT.model == "BAAI/bge-small-en-v1.5"
    assert (DEFAULT.table, DEFAULT.dims) == ("doc_chunks", 384)
    assert THRESHOLD == DEFAULT.threshold == 0.60


def test_every_embedding_has_its_own_table() -> None:
    tables = [e.table for e in EMBEDDINGS.values()]
    assert len(set(tables)) == len(tables)


def test_table_is_created_with_the_size_of_its_embedding() -> None:
    statement = create_table(EMBEDDINGS["multilingual"]).as_string(None)
    assert '"doc_chunks_multilingual"' in statement
    assert "vector(768)" in statement
