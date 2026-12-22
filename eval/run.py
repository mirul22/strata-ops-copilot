import argparse
import json
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Literal

from dotenv import load_dotenv

from eval.schema import load_questions, question_set
from eval.score import Metric, Result, failed_at, failures, score, summarize
from rag.answer import THRESHOLD, answer
from rag.index import MODEL
from rag.llm import Provider, provider_from_env
from rag.llm_answer import llm_answer
from rag.retrieve import embed_query, retrieve
from rag.store import connect
from rag.translate import Translation, translate

EVAL_DIR = Path(__file__).parent
QUESTIONS = EVAL_DIR / "questions.jsonl"
RESULTS_DIR = EVAL_DIR / "results"


def run(
    k: int,
    provider: Provider | None,
    name: Literal["english", "malay"] = "english",
    translator: Provider | None = None,
) -> list[Result]:
    """With no provider the answer is the extract; otherwise the LLM writes it.
    With a translator, the search uses the question in English."""
    results = []
    # Loads the model, so the first question is timed like the rest.
    embed_query("warm up")
    with connect() as conn:
        for question in question_set(load_questions(QUESTIONS), name):
            translated = None
            if translator:
                translated = translate(question.question, translator)
            search_text = translated.text if translated else question.question
            start = perf_counter()
            vector = embed_query(search_text)
            hits = retrieve(conn, vector, k, question.building)
            search_ms = round((perf_counter() - start) * 1000)
            if provider is None:
                text = answer(hits)
                result = score(question, hits, text)
                result = replace(result, search_ms=search_ms)
                results.append(with_translation(result, translated))
                continue
            generated = llm_answer(question.question, hits, provider, search_text)
            result = score(question, hits, generated.text)
            result = replace(result, search_ms=search_ms)
            if generated.completion:
                result = replace(
                    result,
                    rejected=generated.rejected,
                    leaked=generated.leaked,
                    sources_added=generated.sources_added,
                    order_corrected=generated.order_corrected,
                    input_tokens=generated.completion.input_tokens,
                    output_tokens=generated.completion.output_tokens,
                    latency_ms=generated.completion.latency_ms,
                )
            results.append(with_translation(result, translated))
    return results


def with_translation(result: Result, translated: Translation | None) -> Result:
    if not translated or not translated.completion:
        return result
    return replace(
        result,
        search_text=translated.text,
        rewrite_input_tokens=translated.completion.input_tokens,
        rewrite_output_tokens=translated.completion.output_tokens,
        rewrite_ms=translated.completion.latency_ms,
    )


def rewrite_line(results: list[Result]) -> str:
    done = [r for r in results if r.search_text]
    if not done:
        return f"Translation: 0 of {len(results)} questions"
    tokens_in = sum(r.rewrite_input_tokens for r in results)
    tokens_out = sum(r.rewrite_output_tokens for r in results)
    times = [r.rewrite_ms for r in done]
    return (
        f"Translation: {len(done)} of {len(results)} questions, "
        f"{tokens_in} tokens in, {tokens_out} out, "
        f"median {median(times):.0f} ms, slowest {max(times)} ms"
    )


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
    rows = [
        "| Question | Category | Failed at | Failed checks | Retrieved |",
        "|---|---|---|---|---|",
    ]
    for result in results:
        failed = failures(result)
        if failed:
            retrieved = ", ".join(result.retrieved) or "nothing"
            rows.append(
                f"| {result.id} | {result.category} | {failed_at(result)} "
                f"| {', '.join(failed)} | {retrieved} |"
            )
    return "\n".join(rows) if len(rows) > 2 else "No failed checks."


def new_result_path(label: str, results_dir: Path = RESULTS_DIR) -> Path:
    """Each run is a record, so an existing one is never replaced."""
    path = results_dir / f"{label}.json"
    if path.exists():
        raise SystemExit(f"{path.name} already exists. Choose another --label.")
    return path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m eval.run")
    parser.add_argument("--label", required=True, help="name for this run")
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--answer", choices=["extract", "llm"], default="extract")
    parser.add_argument("--questions", choices=["english", "malay"], default="english")
    parser.add_argument(
        "--translate",
        action="store_true",
        help="translate before the search, also when the answer is an extract",
    )
    args = parser.parse_args(argv)
    load_dotenv()

    # Checked before the run, so a paid run is not lost to a used label.
    path = new_result_path(args.label)
    provider = provider_from_env() if args.answer == "llm" else None
    translator = provider or (provider_from_env() if args.translate else None)
    results = run(args.k, provider, args.questions, translator)
    metrics = summarize(results)
    RESULTS_DIR.mkdir(exist_ok=True)
    report = {
        "label": args.label,
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "k": args.k,
        "threshold": THRESHOLD,
        "embedding": MODEL,
        "answer": args.answer,
        "questions": args.questions,
        "provider": provider.name if provider else None,
        "model": getattr(provider, "model", None),
        "translator": getattr(translator, "model", translator and translator.name),
        "metrics": [asdict(m) | {"rate": round(m.rate, 3)} for m in metrics],
        "results": [asdict(r) for r in results],
    }
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    answered_by = provider.name if provider else "extract"
    print(f"Run '{args.label}', k={args.k}, {answered_by}")
    print(f"Embedding: {MODEL}, threshold={THRESHOLD}\n")
    if translator:
        print(rewrite_line(results) + "\n")
    print(metrics_table(metrics))
    print()
    print(category_table(results))
    print()
    print(failures_table(results))
    print(f"\nSaved {path}")


if __name__ == "__main__":
    main()
