import json
from pathlib import Path

import pytest

from eval.rescore import rescore
from eval.run import new_result_path

ANSWER = (
    "10 pm [1], 11 pm [2]. Conflict: [2] is newer and applies.\n\nSources:\n"
    "[1] cem-by-laws.pdf, 3. Barbecue pit, page 1, undated\n"
    "[2] cem-agm-2025.pdf, 4. Barbecue pit, page 1, dated 2025-07-12"
)
SAVED = {
    "label": "old",
    "run_at": "2026-12-14T08:35:35+00:00",
    "model": "some-model",
    "metrics": [],
    "results": [
        {
            "id": "Q17",
            "retrieved": ["cem-by-laws.pdf", "cem-agm-2025.pdf"],
            "citation_correct": False,
            "answer": ANSWER,
            "rejected": False,
            "leaked": False,
            "sources_added": 1,
            "input_tokens": 500,
            "output_tokens": 40,
            "latency_ms": 900,
        }
    ],
}


def test_rescore_uses_the_current_scorer_and_keeps_the_answer() -> None:
    report = rescore(SAVED, "new")
    result = report["results"][0]
    assert result["citation_correct"]
    assert result["order_left_open"] is False
    assert result["answer"] == ANSWER


def test_rescore_keeps_cost_latency_and_origin() -> None:
    report = rescore(SAVED, "new")
    result = report["results"][0]
    assert (result["input_tokens"], result["output_tokens"]) == (500, 40)
    assert (result["latency_ms"], result["sources_added"]) == (900, 1)
    assert (report["label"], report["rescored_from"]) == ("new", "old")
    assert (report["run_at"], report["model"]) == (SAVED["run_at"], "some-model")


def test_rescore_keeps_passage_scores() -> None:
    row = {
        "id": "Q17",
        "retrieved": ["cem-agm-2025.pdf"],
        "retrieved_scores": [0.7, 0.55],
        "above_threshold": True,
        "answer": ANSWER,
    }
    result = rescore(SAVED | {"results": [row]}, "new")["results"][0]
    assert result["retrieved_scores"] == [0.7, 0.55]
    assert result["above_threshold"]


def test_rescore_unknown_question_is_an_error() -> None:
    row = {"id": "Q99", "retrieved": [], "answer": "x"}
    with pytest.raises(SystemExit, match="Q99"):
        rescore(SAVED | {"results": [row]}, "new")


def test_new_result_path_refuses_an_existing_label(tmp_path: Path) -> None:
    (tmp_path / "used.json").write_text(json.dumps(SAVED), encoding="utf-8")
    with pytest.raises(SystemExit, match="used.json already exists"):
        new_result_path("used", tmp_path)
    assert new_result_path("fresh", tmp_path) == tmp_path / "fresh.json"
