import argparse

import psycopg
from dotenv import load_dotenv

from rag.answer import answer
from rag.llm import Provider, provider_from_env
from rag.llm_answer import LlmAnswer, llm_answer
from rag.retrieve import embed_query, retrieve
from rag.store import connect
from rag.translate import translate


def answer_question(
    conn: psycopg.Connection,
    question: str,
    provider: Provider,
    building: str | None = None,
    k: int = 5,
) -> LlmAnswer:
    english = translate(question, provider).text
    hits = retrieve(conn, embed_query(english), k, building)
    return llm_answer(question, hits, provider, english)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m rag.ask")
    parser.add_argument("question")
    parser.add_argument("--building", choices=["MER", "CEM", "SER"])
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--answer", choices=["extract", "llm"], default="extract")
    args = parser.parse_args(argv)
    load_dotenv()
    with connect() as conn:
        if args.answer == "extract":
            hits = retrieve(conn, embed_query(args.question), args.k, args.building)
            print(answer(hits))
            return
        result = answer_question(
            conn, args.question, provider_from_env(), args.building, args.k
        )
    print(result.text)
    if result.rejected:
        print(
            "\n(The model's answer was rejected: it cited a passage it was not given.)"
        )


if __name__ == "__main__":
    main()
