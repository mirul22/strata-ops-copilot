import argparse

from rag.answer import answer
from rag.retrieve import embed_query, retrieve
from rag.store import connect


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m rag.ask")
    parser.add_argument("question")
    parser.add_argument("--building", choices=["MER", "CEM", "SER"])
    parser.add_argument("-k", type=int, default=5)
    args = parser.parse_args(argv)
    with connect() as conn:
        hits = retrieve(conn, embed_query(args.question), args.k, args.building)
    print(answer(hits))


if __name__ == "__main__":
    main()
