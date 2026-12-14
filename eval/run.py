import argparse
import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from eval.schema import load_questions
from eval.score import Metric, Result, failures, score, summarize
from rag.answer import THRESHOLD, answer
from rag.retrieve import embed_query, retrieve
from rag.store import connect

EVAL_DIR = Path(__file__).parent
QUESTIONS = EVAL_DIR / "questions.jsonl"
RESULTS_DIR = EVAL_DIR / "results"


def run(k: int) -> list[Result]:
    results = []
    with connect() as conn:
        for question in load_questions(QUESTIONS):
            vector = embed_query(question.question)
            hits = retrieve(conn, vector, k, question.building)
            results.append(score(question, hits, answer(hits)))
    return results


def metrics_table(metrics: list[Metric]) -> str:
    rows = ["| Metric | Passed | Rate |", "|---|---|---|"]
    rows += [f"| {m.name} | {m.passed}/{m.total} | {m.rate:.2f} |" for m in metrics]
    return "\n".join(rows)


def category_table(results: list[Result]) -> str:
    rows = ["| Category | Questions | All checks passed |", "|---|---|---|"]
    for category in dict.fromkeys(r.category for r in results):
        group = [r for r in results if r.category == category]
        passed = sum(not failures(r) for r in group)
        rows.append(f"| {category} | {len(group)} | {passed} |")
    return "\n".join(rows)


def failures_table(results: list[Result]) -> str:
    rows = ["| Question | Category | Failed checks | Retrieved |", "|---|---|---|---|"]
    for result in results:
        failed = failures(result)
        if failed:
            retrieved = ", ".join(result.retrieved) or "nothing"
            rows.append(
                f"| {result.id} | {result.category} | {', '.join(failed)} "
                f"| {retrieved} |"
            )
    return "\n".join(rows) if len(rows) > 2 else "No failed checks."


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m eval.run")
    parser.add_argument("--label", required=True, help="name for this run")
    parser.add_argument("-k", type=int, default=5)
    args = parser.parse_args(argv)

    results = run(args.k)
    metrics = summarize(results)
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"{args.label}.json"
    report = {
        "label": args.label,
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "k": args.k,
        "threshold": THRESHOLD,
        "metrics": [asdict(m) | {"rate": round(m.rate, 3)} for m in metrics],
        "results": [asdict(r) for r in results],
    }
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    print(f"Run '{args.label}', k={args.k}, threshold={THRESHOLD}\n")
    print(metrics_table(metrics))
    print()
    print(category_table(results))
    print()
    print(failures_table(results))
    print(f"\nSaved {path}")


if __name__ == "__main__":
    main()
