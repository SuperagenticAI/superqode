"""Shadow calibration comparison of Gemini decision models on labeled examples.

Runs gemini-decision-1 and gemini-decision-2 side by side over labeled
factory_route examples in shadow mode: decisions are recorded and scored,
never enforced. Reports accuracy, coverage, abstention, confidence
calibration (Brier score and ECE), cross-model agreement, and latency.
Outputs contain no secrets.

A live run needs GEMINI_API_KEY (or SUPERQODE_SYSTEMONE_API_KEY). Use
``--client stub`` to validate the pipeline without network or credentials.
The bundled starter examples are a plumbing fixture: review their labels
before treating a comparison as adoption evidence.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from superqode.systemone.config import SystemOneSettings, build_client  # noqa: E402
from superqode.systemone.decision import evaluate_decision  # noqa: E402
from superqode.systemone.pack import load_pack  # noqa: E402
from superqode.systemone.providers import get_provider  # noqa: E402
from superqode.systemone.tune import normalize_examples, read_examples  # noqa: E402

DEFAULT_EXAMPLES = ROOT / "tests/fixtures/systemone/factory-route-comparison.jsonl"
DEFAULT_MODELS = ("gemini-decision-1", "gemini-decision-2")


def load_labeled_examples(path: Path, pack) -> list[dict]:
    rows = normalize_examples(read_examples(path), pack)
    unlabeled = [row["id"] for row in rows if row.get("label") is None]
    if unlabeled:
        raise ValueError(f"Every comparison example needs a label; missing: {', '.join(unlabeled)}")
    return rows


def build_comparison_client(model: str, *, kind: str, timeout_ms: int):
    if kind == "stub":
        from superqode.systemone.client import StubSystemOneClient

        return StubSystemOneClient()
    definition = get_provider("google")
    if model not in definition.models:
        raise ValueError(f"Unsupported Google decision model: {model}")
    settings = SystemOneSettings(
        enabled=True,
        client="live",
        provider="google",
        model=model,
        mode="shadow",
        pack="factory_route",
        endpoint=definition.endpoint,
        api_key_env=definition.api_key_env,
        timeout_ms=timeout_ms,
    )
    return build_client(settings)


async def evaluate_one(client, pack, row: dict, model: str, repetition: int) -> dict:
    qid = next(iter(pack.questions))
    started = time.monotonic()
    record = {
        "model": model,
        "repetition": repetition,
        "id": row["id"],
        "expected": row["label"],
        "predicted": None,
        "status": "error",
        "correct": False,
        "confidence": None,
        "probabilities": {},
        "latency_ms": None,
        "error": None,
    }
    try:
        decision = await evaluate_decision(client, row["state"], pack)
    except Exception as exc:  # transport/schema failures are evidence, not crashes
        record["error"] = f"{type(exc).__name__}: {exc}"
        record["latency_ms"] = round((time.monotonic() - started) * 1000, 1)
        return record
    answer = decision.answers.get(qid, {})
    record.update(
        predicted=decision.outputs.get(qid),
        status=decision.status,
        correct=decision.status == "decided" and decision.outputs.get(qid) == row["label"],
        confidence=answer.get("confidence"),
        probabilities=answer.get("probabilities", {}),
        latency_ms=round((time.monotonic() - started) * 1000, 1),
    )
    return record


async def run_comparison(rows, pack, clients: dict, repetitions: int = 1) -> list[dict]:
    """Sequential evaluations; model order rotates per row to reduce order bias."""
    models = list(clients)
    records = []
    for repetition in range(1, repetitions + 1):
        for index, row in enumerate(rows):
            order = (
                models[(index + repetition - 1) % len(models) :]
                + models[: (index + repetition - 1) % len(models)]
            )
            for model in order:
                records.append(await evaluate_one(clients[model], pack, row, model, repetition))
    return records


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return round(ordered[index], 1)


def calibration(records: list[dict]) -> dict:
    """Brier score and 10-bin ECE over decided rows, using chosen-label confidence."""
    decided = [r for r in records if r["status"] == "decided" and r["confidence"] is not None]
    if not decided:
        return {
            "brier": None,
            "ece": None,
            "mean_confidence_correct": None,
            "mean_confidence_incorrect": None,
        }
    brier = statistics.mean((r["confidence"] - float(r["correct"])) ** 2 for r in decided)
    bins: dict[int, list[dict]] = {}
    for r in decided:
        bins.setdefault(min(9, int(r["confidence"] * 10)), []).append(r)
    ece = sum(
        len(members)
        / len(decided)
        * abs(
            statistics.mean(r["confidence"] for r in members)
            - statistics.mean(float(r["correct"]) for r in members)
        )
        for members in bins.values()
    )
    correct = [r["confidence"] for r in decided if r["correct"]]
    incorrect = [r["confidence"] for r in decided if not r["correct"]]
    return {
        "brier": round(brier, 4),
        "ece": round(ece, 4),
        "mean_confidence_correct": round(statistics.mean(correct), 4) if correct else None,
        "mean_confidence_incorrect": round(statistics.mean(incorrect), 4) if incorrect else None,
    }


def summarize(records: list[dict]) -> dict:
    total = len(records)
    decided = [r for r in records if r["status"] == "decided"]
    errors = [r for r in records if r["status"] == "error"]
    latencies = [r["latency_ms"] for r in records if r["latency_ms"] is not None]
    per_label: dict[str, dict] = {}
    for r in records:
        bucket = per_label.setdefault(r["expected"], {"total": 0, "correct": 0})
        bucket["total"] += 1
        bucket["correct"] += int(r["correct"])
    return {
        "evaluations": total,
        "decided": len(decided),
        "abstained": total - len(decided) - len(errors),
        "errors": len(errors),
        "accuracy": round(sum(r["correct"] for r in records) / total, 4) if total else None,
        "accuracy_when_decided": round(sum(r["correct"] for r in decided) / len(decided), 4)
        if decided
        else None,
        "coverage": round(len(decided) / total, 4) if total else None,
        "latency_p50_ms": _percentile(latencies, 0.5),
        "latency_p95_ms": _percentile(latencies, 0.95),
        "per_label": per_label,
        **calibration(records),
    }


def agreement(records: list[dict], models: list[str]) -> dict | None:
    if len(models) != 2:
        return None
    by_row: dict[tuple, dict] = {}
    for r in records:
        by_row.setdefault((r["repetition"], r["id"]), {})[r["model"]] = r
    both_decided, same = 0, 0
    for pair in by_row.values():
        a, b = pair.get(models[0]), pair.get(models[1])
        if a and b and a["status"] == "decided" and b["status"] == "decided":
            both_decided += 1
            same += int(a["predicted"] == b["predicted"])
    return {
        "rows_both_decided": both_decided,
        "agreement": round(same / both_decided, 4) if both_decided else None,
    }


def git_revision() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        return ""


def write_outputs(output: Path, report: dict, records: list[dict]) -> None:
    output.mkdir(parents=True, exist_ok=False)
    (output / "evaluations.jsonl").write_text(
        "".join(json.dumps(r, sort_keys=True) + "\n" for r in records)
    )
    (output / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    lines = [
        "# Gemini decision model shadow comparison",
        "",
        f"- When: {report['timestamp']}",
        f"- Pack: {report['pack']} ({report['pack_hash'][:12]}…)",
        f"- Examples: {report['examples']} rows from `{report['examples_path']}`",
        f"- Client: {report['client']} · repetitions: {report['repetitions']}",
        "",
        "| Model | Accuracy | Coverage | Errors | Brier | ECE | p50 ms | p95 ms |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for model, summary in report["models"].items():
        lines.append(
            f"| {model} | {summary['accuracy']} | {summary['coverage']} | {summary['errors']} "
            f"| {summary['brier']} | {summary['ece']} | {summary['latency_p50_ms']} | {summary['latency_p95_ms']} |"
        )
    if report.get("agreement"):
        lines += ["", f"Cross-model agreement (both decided): {report['agreement']}"]
    lines += [
        "",
        "Shadow mode only: no decision was enforced and no policy changed.",
        "Starter fixture labels are unreviewed; human-review labels before adoption decisions.",
        "Lower Brier/ECE means better-calibrated confidence; abstention is not an error.",
        "",
    ]
    (output / "report.md").write_text("\n".join(lines))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--examples", type=Path, default=DEFAULT_EXAMPLES)
    parser.add_argument("--pack", default="factory_route")
    parser.add_argument("--models", default=",".join(DEFAULT_MODELS))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--timeout-ms", type=int, default=15000)
    parser.add_argument("--client", choices=("live", "stub"), default="live")
    parser.add_argument("--limit", type=int, default=0, help="Evaluate only the first N examples")
    args = parser.parse_args(argv)
    if args.repetitions < 1:
        parser.error("--repetitions must be positive")
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    if not models:
        parser.error("--models must name at least one model")
    if args.client == "live" and not (
        os.environ.get("GEMINI_API_KEY") or os.environ.get("SUPERQODE_SYSTEMONE_API_KEY")
    ):
        print(
            "No Gemini credentials found. Set GEMINI_API_KEY (or SUPERQODE_SYSTEMONE_API_KEY), "
            "or rerun with --client stub to validate the pipeline offline.",
            file=sys.stderr,
        )
        return 2
    pack = load_pack(args.pack)
    rows = load_labeled_examples(args.examples, pack)
    if args.limit:
        rows = rows[: args.limit]
    clients = {
        model: build_comparison_client(model, kind=args.client, timeout_ms=args.timeout_ms)
        for model in models
    }
    records = asyncio.run(run_comparison(rows, pack, clients, args.repetitions))
    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_revision": git_revision(),
        "pack": pack.id,
        "pack_hash": pack.content_hash(),
        "examples": len(rows),
        "examples_path": str(args.examples),
        "examples_sha256": hashlib.sha256(args.examples.read_bytes()).hexdigest(),
        "client": args.client,
        "repetitions": args.repetitions,
        "models": {
            model: summarize([r for r in records if r["model"] == model]) for model in models
        },
        "agreement": agreement(records, models),
    }
    write_outputs(args.output, report, records)
    print(f"Wrote {args.output / 'report.md'}")
    for model, summary in report["models"].items():
        print(
            f"{model}: accuracy={summary['accuracy']} coverage={summary['coverage']} "
            f"brier={summary['brier']} ece={summary['ece']} errors={summary['errors']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
