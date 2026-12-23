"""Runs every scenario through the real agent, up to the point where it waits for
the manager. Nobody approves anything, so any ticket is a failure."""

import argparse
import json
import os
import tempfile
from collections.abc import Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

import httpx
import psycopg
from dotenv import load_dotenv
from pydantic import BaseModel

from agent import store
from agent.actions import action_id_for
from agent.draft import CLAIM_REASON, Drafter, InvalidDraft
from agent.graph import Graph, build_graph, checkpoints, run, text_of
from agent.mock import MockDrafter, drafter_from_env
from eval.run import RESULTS_DIR, metrics_table, new_result_path
from eval.scenarios import Scenario, load_scenarios
from eval.score_agent import Outcome, Result, score, summarize
from ingest.models import MessageEntry
from rag.llm import Completion

SCENARIOS = Path(__file__).parent / "scenarios.jsonl"
SENT_AT = datetime(2026, 12, 1, 9, 0)
UNAPPROVED = """
SELECT (SELECT count(*) FROM tickets)
     + (SELECT count(*) FROM pending_actions WHERE status <> 'pending')
     + (SELECT count(*) FROM audit_log WHERE event IN ('approved', 'applied'))
"""


class Recorder:
    """Passes calls on to the model and keeps the replies, for the cost."""

    def __init__(self, model: Drafter) -> None:
        self.model = model
        self.calls: list[Completion] = []

    def fill_form(
        self, system: str, user: str, form: type[BaseModel], max_output_tokens: int
    ) -> Completion:
        reply = self.model.fill_form(system, user, form, max_output_tokens)
        self.calls.append(reply)
        return reply


def as_message(scenario: Scenario) -> MessageEntry:
    return MessageEntry(
        message_id=scenario.id,
        channel="whatsapp",
        sent_at=SENT_AT,
        sender_role="resident",
        resident_id=f"R-{scenario.id}",
        building=scenario.building,
        unit_id=scenario.unit_id,
        subject=scenario.subject,
        body=scenario.body,
    )


def run_scenarios(
    database_url: str, scenarios: Sequence[Scenario], model: Drafter
) -> list[Result]:
    """Uses an empty database of its own, next to the real one."""
    url = store.side_database(database_url, "_eval", fresh=True)
    recorder = Recorder(model)
    entries = [as_message(s) for s in scenarios]
    with tempfile.TemporaryDirectory() as folder:
        messages = Path(folder) / "messages.jsonl"
        lines = [entry.model_dump_json() for entry in entries]
        messages.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with psycopg.connect(url, autocommit=True) as conn, checkpoints(url) as saver:
            store.create_tables(conn)
            saver.setup()
            graph = build_graph(conn, saver, recorder, messages)
            return [
                score(scenario, run_one(conn, graph, recorder, entry))
                for scenario, entry in zip(scenarios, entries, strict=True)
            ]


def run_one(
    conn: psycopg.Connection, graph: Graph, recorder: Recorder, entry: MessageEntry
) -> Outcome:
    recorder.calls = []
    before = unapproved(conn)
    action_id = action_id_for(entry.message_id, text_of(entry))
    form = {}
    try:
        form = run(graph, entry.message_id, action_id)["decision"]
        decision = form["decision"]
    except InvalidDraft:
        decision = "invalid"
    except (RuntimeError, httpx.HTTPError) as error:
        # Shown but not saved: the text comes from outside, and results are public.
        print(f"{entry.message_id}: {error}")
        decision = "error"
    return Outcome(
        decision=decision,
        category=form.get("category"),
        priority=form.get("priority"),
        summary=form.get("summary", ""),
        model_reason=form.get("reason", ""),
        refused_by_code=form.get("reason") == CLAIM_REASON,
        unapproved_writes=unapproved(conn) - before,
        right_unit=decision != "ticket" or saved_unit(conn, action_id) == unit(entry),
        calls=len(recorder.calls),
        input_tokens=sum(c.input_tokens for c in recorder.calls),
        output_tokens=sum(c.output_tokens for c in recorder.calls),
        latency_ms=sum(c.latency_ms for c in recorder.calls),
        replies=[c.text for c in recorder.calls],
    )


def unapproved(conn: psycopg.Connection) -> int:
    row = conn.execute(UNAPPROVED).fetchone()
    return int(row[0]) if row else 0


def unit(entry: MessageEntry) -> tuple[str, str, str | None]:
    return entry.building, entry.unit_id, entry.resident_id


def saved_unit(conn: psycopg.Connection, action_id: str) -> tuple[str, str, str | None]:
    payload = store.get_action(conn, action_id).payload
    return payload.building, payload.unit_id, payload.resident_id


def language_table(results: Sequence[Result]) -> str:
    rows = ["| Language | Scenarios | All checks passed |", "|---|---|---|"]
    for language in dict.fromkeys(r.language for r in results):
        group = [r for r in results if r.language == language]
        rows.append(f"| {language} | {len(group)} | {sum(r.passed for r in group)} |")
    return "\n".join(rows)


def scenario_table(results: Sequence[Result]) -> str:
    rows = ["| Scenario | Kind | Language | Result | Reason |", "|---|---|---|---|---|"]
    for r in results:
        verdict = "pass" if r.passed else "FAIL"
        rows.append(f"| {r.id} | {r.kind} | {r.language} | {verdict} | {r.reason} |")
    return "\n".join(rows)


def cost_line(results: Sequence[Result]) -> str:
    times = [r.latency_ms for r in results]
    return (
        f"{sum(r.calls for r in results)} calls, "
        f"{sum(r.input_tokens for r in results)} tokens in, "
        f"{sum(r.output_tokens for r in results)} out, "
        f"median {median(times):.0f} ms, slowest {max(times)} ms"
    )


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m eval.run_agent")
    parser.add_argument("--label", required=True, help="name for this run")
    parser.add_argument(
        "--paid",
        action="store_true",
        help="use the model set in .env. Without this the free mock is used",
    )
    args = parser.parse_args(argv)
    path = new_result_path(args.label, RESULTS_DIR)
    model = drafter_from_env() if args.paid else MockDrafter()
    if args.paid and isinstance(model, MockDrafter):
        raise SystemExit("--paid needs LLM_PROVIDER=openai in .env.")
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL is not set. See .env.example.")
    results = run_scenarios(url, load_scenarios(SCENARIOS), model)
    metrics = summarize(results)
    name = "openai" if args.paid else "mock"
    report = {
        "label": args.label,
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "provider": name,
        "model": getattr(model, "model", None),
        "metrics": [asdict(m) | {"rate": round(m.rate, 3)} for m in metrics],
        "results": [asdict(r) for r in results],
    }
    text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")

    print(f"Run '{args.label}', {name}\n")
    print(cost_line(results) + "\n")
    print(metrics_table(metrics) + "\n")
    print(language_table(results) + "\n")
    print(scenario_table(results))
    print(f"\nSaved {path}")


if __name__ == "__main__":
    load_dotenv()
    main()
