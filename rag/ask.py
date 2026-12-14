import argparse

from dotenv import load_dotenv

from rag.answer import answer
from rag.llm import provider_from_env
from rag.llm_answer import llm_answer
from rag.retrieve import embed_query, retrieve
from rag.store import connect


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m rag.ask")
    parser.add_argument("question")
    parser.add_argument("--building", choices=["MER", "CEM", "SER"])
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--answer", choices=["extract", "llm"], default="extract")
    args = parser.parse_args(argv)
    load_dotenv()
    with connect() as conn:
        hits = retrieve(conn, embed_query(args.question), args.k, args.building)
    if args.answer == "extract":
        print(answer(hits))
        return
    result = llm_answer(args.question, hits, provider_from_env())
    print(result.text)
    if result.rejected:
        print(
            "\n(The model's answer was rejected: it cited a passage it was not given.)"
        )


if __name__ == "__main__":
    main()
