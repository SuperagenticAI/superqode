"""Deterministic tests for the Gemini decision shadow-comparison runner."""

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_module():
    spec = importlib.util.spec_from_file_location(
        "compare_gemini_decisions", ROOT / "scripts/compare_gemini_decisions.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


compare = _load_module()

from superqode.systemone.client import SystemOneError  # noqa: E402
from superqode.systemone.pack import load_pack  # noqa: E402
from superqode.systemone.types import bind_answers, coerce_questions  # noqa: E402


class FakeClient:
    """Answer each state with a fixed policy: correct, wrong, uncertain, or error."""

    name = "fake"

    def __init__(self, behavior: str, confidence: float):
        self.behavior = behavior
        self.confidence = confidence

    async def evaluate(self, state, questions):
        if self.behavior == "error":
            raise SystemOneError("simulated transport failure")
        bound = coerce_questions(questions)
        qid, question = next(iter(bound.items()))
        options = question.options
        expected = state["expected_label"]
        if self.behavior == "correct":
            choice = expected
        elif self.behavior == "wrong":
            choice = next(o for o in options if o != expected)
        else:  # uncertain
            choice = options[0]
        probabilities = {
            o: (self.confidence if o == choice else (1 - self.confidence) / (len(options) - 1))
            for o in options
        }
        return bind_answers(
            bound,
            {
                qid: {
                    "choice": choice,
                    "confidence": self.confidence,
                    "probabilities": probabilities,
                }
            },
        )


@pytest.fixture()
def pack():
    return load_pack("factory_route")


@pytest.fixture()
def rows(pack):
    return compare.load_labeled_examples(compare.DEFAULT_EXAMPLES, pack)


def _rows_with_labels(rows):
    # FakeClient reads the expected label from the state to simulate a policy.
    return [{**row, "state": {**row["state"], "expected_label": row["label"]}} for row in rows]


def test_starter_dataset_is_labeled_and_covers_every_route(rows, pack):
    assert len(rows) == 28
    options = set(next(iter(pack.questions.values())).criteria)
    assert {row["label"] for row in rows} == options
    assert len({row["id"] for row in rows}) == len(rows)
    assert all(row["rationale"] for row in rows)


def test_unlabeled_examples_are_rejected(tmp_path, pack):
    path = tmp_path / "examples.jsonl"
    path.write_text(json.dumps({"id": "x", "state": {"task": "anything"}}) + "\n")
    with pytest.raises(ValueError, match="needs a label"):
        compare.load_labeled_examples(path, pack)


@pytest.mark.asyncio
async def test_comparison_metrics_separate_calibration_from_accuracy(pack, rows):
    sample = _rows_with_labels(rows[:6])
    clients = {
        "gemini-decision-1": FakeClient("correct", 0.9),
        "gemini-decision-2": FakeClient("wrong", 0.95),
    }
    records = await compare.run_comparison(sample, pack, clients)
    assert len(records) == 12
    good = compare.summarize([r for r in records if r["model"] == "gemini-decision-1"])
    bad = compare.summarize([r for r in records if r["model"] == "gemini-decision-2"])
    assert good["accuracy"] == 1.0 and good["coverage"] == 1.0
    assert bad["accuracy"] == 0.0 and bad["coverage"] == 1.0
    assert good["brier"] == pytest.approx(0.01, abs=1e-3)
    assert bad["brier"] == pytest.approx(0.9025, abs=1e-3)
    assert good["ece"] == pytest.approx(0.1, abs=1e-3)
    assert bad["ece"] == pytest.approx(0.95, abs=1e-3)
    agree = compare.agreement(records, list(clients))
    assert agree == {"rows_both_decided": 6, "agreement": 0.0}


@pytest.mark.asyncio
async def test_abstention_and_errors_are_counted_not_crashes(pack, rows):
    sample = _rows_with_labels(rows[:3])
    clients = {
        "gemini-decision-1": FakeClient("uncertain", 0.5),
        "gemini-decision-2": FakeClient("error", 0.9),
    }
    records = await compare.run_comparison(sample, pack, clients)
    cautious = compare.summarize([r for r in records if r["model"] == "gemini-decision-1"])
    broken = compare.summarize([r for r in records if r["model"] == "gemini-decision-2"])
    assert cautious["abstained"] == 3 and cautious["errors"] == 0
    assert cautious["accuracy"] == 0.0 and cautious["brier"] is None
    assert broken["errors"] == 3 and broken["coverage"] == 0.0
    assert all(r["error"] for r in records if r["model"] == "gemini-decision-2")


@pytest.mark.asyncio
async def test_repetitions_rotate_model_order(pack, rows):
    sample = _rows_with_labels(rows[:2])
    clients = {"a": FakeClient("correct", 0.9), "b": FakeClient("correct", 0.9)}
    records = await compare.run_comparison(sample, pack, clients, repetitions=2)
    assert len(records) == 8
    firsts = [r["model"] for r in records if r["id"] == sample[0]["id"]]
    assert firsts == ["a", "b", "b", "a"]


def test_live_run_requires_credentials(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("SUPERQODE_SYSTEMONE_API_KEY", raising=False)
    assert compare.main(["--output", str(tmp_path / "out")]) == 2
    assert not (tmp_path / "out").exists()


def test_stub_run_writes_secret_free_report(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-secret-for-test")
    code = compare.main(["--client", "stub", "--limit", "4", "--output", str(tmp_path / "out")])
    assert code == 0
    out = tmp_path / "out"
    report = json.loads((out / "report.json").read_text())
    assert set(report["models"]) == set(compare.DEFAULT_MODELS)
    assert report["examples"] == 4
    assert report["pack"] == "factory_route" and report["pack_hash"]
    markdown = (out / "report.md").read_text()
    assert "gemini-decision-2" in markdown and "Shadow mode only" in markdown
    for path in out.iterdir():
        assert "fake-secret-for-test" not in path.read_text()
    lines = (out / "evaluations.jsonl").read_text().splitlines()
    assert len(lines) == 8  # 4 examples x 2 models


def test_output_directory_is_not_overwritten(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-secret-for-test")
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(FileExistsError):
        compare.main(["--client", "stub", "--limit", "1", "--output", str(out)])
