from dataclasses import dataclass


@dataclass(frozen=True)
class Embedding:
    model: str
    table: str
    dims: int
    threshold: float


# Each model has its own table, so trying one never touches the working index.
# Scores of different models are not comparable, so each has its own threshold.
EMBEDDINGS = {
    # Off-topic questions topped out near 0.47 and on-topic ones started at 0.65
    # (12 documents), so 0.60 sits in the gap.
    "bge-small": Embedding("BAAI/bge-small-en-v1.5", "doc_chunks", 384, 0.60),
    # On trial for Malay questions. Zero lets every passage through until its
    # scores have been measured.
    "multilingual": Embedding(
        "sentence-transformers/paraphrase-multilingual-mpnet-base-v2",
        "doc_chunks_multilingual",
        768,
        0.0,
    ),
}
DEFAULT_NAME = "bge-small"
DEFAULT = EMBEDDINGS[DEFAULT_NAME]
