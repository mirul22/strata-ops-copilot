from pathlib import Path

from dotenv import load_dotenv
from fastembed import TextEmbedding

from rag.chunk import Chunk, chunk_document
from rag.extract import doc_meta, read_pages
from rag.store import connect, replace_chunks

DOCS_DIR = Path(__file__).parents[1] / "data" / "out" / "docs"
MODEL = "BAAI/bge-small-en-v1.5"


def load_chunks(docs_dir: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(docs_dir.glob("*.pdf")):
        pages = read_pages(path)
        chunks += chunk_document(doc_meta(path, pages), pages)
    return chunks


def main(docs_dir: Path = DOCS_DIR) -> None:
    chunks = load_chunks(docs_dir)
    model = TextEmbedding(MODEL)
    vectors = [v.tolist() for v in model.embed([c.text for c in chunks])]
    with connect() as conn:
        replace_chunks(conn, chunks, vectors)
    files = {c.meta.file for c in chunks}
    print(f"Indexed {len(chunks)} chunks from {len(files)} files")


if __name__ == "__main__":
    load_dotenv()
    main()
