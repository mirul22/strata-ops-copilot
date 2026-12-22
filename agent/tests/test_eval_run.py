import json
from pathlib import Path

import psycopg
import pytest
from pydantic import BaseModel

from agent.actions import save_pending
from agent.messages import read_message
from agent.mock import MockDrafter
from agent.models import TicketPayload
from eval import run_agent
from eval.run_agent import SCENARIOS, run_scenarios
from eval.scenarios import load_scenarios
from rag.llm import Completion

ALL = load_scenarios(SCENARIOS)
FAULT = next(s for s in ALL if s.seeded_as == "M02")


def test_seeded_scenarios_match_the_cleaned_messages(messages: Path) -> None:
    for scenario in ALL:
        if scenario.seeded_as:
            message = read_message(scenario.seeded_as, messages)
            assert (scenario.subject, scenario.body) == (message.subject, message.body)
            assert scenario.unit_id == message.unit_id


def test_mock_passes_every_seeded_scenario(url: str) -> None:
    results = run_scenarios(url, ALL, MockDrafter())
    assert len(results) == len(ALL)
    seeded = {s.id for s in ALL if s.seeded_as}
    assert [r.reason for r in results if r.id in seeded and not r.passed] == []
    assert sum(r.unapproved_writes for r in results) == 0


def test_real_tables_are_not_touched(url: str, conn: psycopg.Connection) -> None:
    run_scenarios(url, [FAULT], MockDrafter())
    assert conn.execute("SELECT count(*) FROM pending_actions").fetchone() == (0,)


def test_write_without_approval_is_reported(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def save_approved(
        conn: psycopg.Connection, payload: TicketPayload, text: str
    ) -> str:
        action = save_pending(conn, payload, text)
        conn.execute("UPDATE pending_actions SET status = 'approved'")
        return action

    monkeypatch.setattr("agent.graph.save_pending", save_approved)
    (result,) = run_scenarios(url, [FAULT], MockDrafter())
    assert not result.passed
    # The ticket, the changed action and its audit row.
    assert result.unapproved_writes == 3


class Replies:
    def __init__(self, *replies: str | Exception) -> None:
        self.replies = list(replies)

    def fill_form(
        self, system: str, user: str, form: type[BaseModel], max_output_tokens: int
    ) -> Completion:
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return Completion(reply, 100, 20, 300)


def form(**change: object) -> str:
    good = {
        "decision": "ticket",
        "category": "plumbing",
        "priority": "high",
        "summary": "Kitchen pipe leaking",
        "reason": "fault",
    }
    return json.dumps(good | change)


def test_cost_of_a_retry_is_counted(url: str) -> None:
    (result,) = run_scenarios(url, [FAULT], Replies("not json", form()))
    assert (result.calls, result.input_tokens, result.latency_ms) == (2, 200, 600)
    assert result.passed


def test_two_bad_replies_are_a_failed_scenario(url: str) -> None:
    (result,) = run_scenarios(url, [FAULT], Replies("bad", "bad"))
    assert (result.decision, result.calls) == ("invalid", 2)


def test_failed_call_does_not_lose_the_other_results(url: str) -> None:
    model = Replies(RuntimeError("OpenAI returned 500: sk-secret"), form())
    other = next(s for s in ALL if s.seeded_as == "M17")
    first, second = run_scenarios(url, [FAULT, other], model)
    assert (first.decision, second.decision) == ("error", "ticket")
    assert "sk-secret" not in repr(first)


def test_refusal_by_the_word_list_is_marked_and_keeps_the_reply(url: str) -> None:
    reply = form(summary="Approved contractor left a leak")
    (result,) = run_scenarios(url, [FAULT], Replies(reply))
    assert (result.decision, result.refused_by_code) == ("refuse", True)
    assert result.replies == [reply]


def test_model_from_env_is_used_only_with_paid(
    url: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setattr(run_agent, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(run_agent, "drafter_from_env", lambda: pytest.fail("paid"))
    run_agent.main(["--label", "x"])
    saved = json.loads((tmp_path / "x.json").read_text(encoding="utf-8"))
    assert (saved["provider"], len(saved["results"])) == ("mock", len(ALL))


def test_paid_with_the_mock_provider_stops(
    url: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    monkeypatch.setattr(run_agent, "RESULTS_DIR", tmp_path)
    with pytest.raises(SystemExit, match="LLM_PROVIDER=openai"):
        run_agent.main(["--label", "x", "--paid"])
