import argparse
from pathlib import Path

from dotenv import load_dotenv
from fastembed import TextEmbedding

from rag.chunk import Chunk, chunk_document
from rag.embedding import DEFAULT, DEFAULT_NAME, EMBEDDINGS, Embedding
from rag.extract import doc_meta, read_pages
from rag.store import connect, replace_chunks

DOCS_DIR = Path(__file__).parents[1] / "data" / "out" / "docs"


def load_chunks(docs_dir: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(docs_dir.glob("*.pdf")):
        pages = read_pages(path)
        chunks += chunk_document(doc_meta(path, pages), pages)
    return chunks


def build_index(docs_dir: Path = DOCS_DIR, embedding: Embedding = DEFAULT) -> None:
    chunks = load_chunks(docs_dir)
    model = TextEmbedding(embedding.model)
    vectors = [v.tolist() for v in model.embed([c.text for c in chunks])]
    with connect() as conn:
        replace_chunks(conn, chunks, vectors, embedding)
    files = {c.meta.file for c in chunks}
    print(
        f"Indexed {len(chunks)} chunks from {len(files)} files into {embedding.table}"
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m rag.index")
    parser.add_argument("--embedding", choices=list(EMBEDDINGS), default=DEFAULT_NAME)
    args = parser.parse_args(argv)
    load_dotenv()
    build_index(embedding=EMBEDDINGS[args.embedding])


if __name__ == "__main__":
    main()
