import argparse
import json
from dataclasses import asdict, replace
from datetime import UTC, datetime
from typing import Any

from eval.run import (
    QUESTIONS,
    RESULTS_DIR,
    category_table,
    failures_table,
    metrics_table,
    new_result_path,
)
from eval.schema import load_questions
from eval.score import Result, score_text, summarize

# Facts about the run itself, which scoring again cannot work out.
MEASURED = (
    "rejected",
    "leaked",
    "sources_added",
    "order_corrected",
    "input_tokens",
    "output_tokens",
    "latency_ms",
    "retrieved_sections",
    "retrieved_scores",
    "above_threshold",
    "passage_found",
    "search_ms",
    "search_text",
    "rewrite_input_tokens",
    "rewrite_output_tokens",
    "rewrite_ms",
)


def rescore(saved: dict[str, Any], label: str) -> dict[str, Any]:
    """Score the saved answers with the current scorer and question set."""
    questions = {q.id: q for q in load_questions(QUESTIONS)}
    results = []
    for row in saved["results"]:
        question = questions.get(row["id"])
        if question is None:
            raise SystemExit(f"{row['id']} is not in the current question set.")
        measured = {key: row[key] for key in MEASURED if key in row}
        result = score_text(question, row["retrieved"], row["answer"])
        results.append(replace(result, **measured))
    return {
        **saved,
        "label": label,
        "rescored_from": saved["label"],
        "rescored_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "metrics": [asdict(m) | {"rate": round(m.rate, 3)} for m in summarize(results)],
        "results": [asdict(r) for r in results],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m eval.rescore")
    parser.add_argument("--from", dest="source", required=True, help="saved run")
    parser.add_argument("--label", required=True, help="name for the new result")
    args = parser.parse_args(argv)
    path = new_result_path(args.label)
    source = RESULTS_DIR / f"{args.source}.json"
    if not source.exists():
        raise SystemExit(f"{source.name} does not exist.")
    report = rescore(json.loads(source.read_text(encoding="utf-8")), args.label)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    results = [Result(**row) for row in report["results"]]
    print(f"'{args.source}' scored again as '{args.label}'\n")
    print(metrics_table(summarize(results)))
    print()
    print(category_table(results))
    print()
    print(failures_table(results))
    print(f"\nSaved {path}")


if __name__ == "__main__":
    main()
