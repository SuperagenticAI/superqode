"""Validated result documents for trusted repository-owned QA commands."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from superqode.gauge.app_verification import LAYERS, _integer


def read_report(path: Path, *, started_ns: int, layer: str) -> dict[str, Any]:
    if not path.is_file() or path.is_symlink():
        raise ValueError("required result report is missing or is a symlink")
    if path.stat().st_mtime_ns < started_ns:
        raise ValueError("result report is stale; the command must produce it in this run")
    if path.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("result report exceeds 8 MiB")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("result report must be a JSON object")
    for field in (
        "skipped",
        "tests_skipped",
        "journeys_skipped",
        "contracts_skipped",
        "disabled",
        "pending",
    ):
        if field in data and data[field] not in (0, [], None):
            raise ValueError(f"result report has skipped or unexecuted checks ({field})")
    native_playwright = layer == "browser" and "suites" in data
    if native_playwright:
        data = playwright_result(data)
    elif data.get("format") != "supergauge.layer-result/1":
        raise ValueError("result report requires format supergauge.layer-result/1")
    if not native_playwright and data.get("layer") != layer:
        raise ValueError("result report layer mismatch")
    _, count, zeros = LAYERS[layer]
    fields = [count, *zeros]
    if layer == "browser":
        fields.append("journeys_passed")
    if layer == "mobile":
        fields.append("tests_passed")
    for field in fields:
        if not _integer(data.get(field)) or data[field] < 0:
            raise ValueError(f"result report requires nonnegative integer {field}")
    if data[count] <= 0:
        raise ValueError(f"result report requires positive {count}")
    if layer in {"browser", "mobile"}:
        passed = data["journeys_passed" if layer == "browser" else "tests_passed"]
        if passed > data[count]:
            raise ValueError("passing count exceeds total")
    return {field: int(data[field]) for field in fields}


def playwright_result(data: dict[str, Any]) -> dict[str, Any]:
    stats = {
        "journeys_total": 0,
        "journeys_passed": 0,
        "page_errors": 0,
        "console_errors": 0,
        "failed_requests": 0,
    }

    def walk(suites):
        if not isinstance(suites, list):
            raise ValueError("invalid Playwright suites")
        for suite in suites:
            for spec in suite.get("specs") or []:
                stats["journeys_total"] += 1
                stats["journeys_passed"] += int(spec.get("ok") is True)
                results = [r for t in spec.get("tests") or [] for r in t.get("results") or []]
                if not results:
                    raise ValueError("Playwright journey has no execution results")
                if any(
                    not t.get("results") or t.get("status") == "skipped"
                    for t in spec.get("tests", [])
                ):
                    raise ValueError("Playwright journey was skipped or unexecuted")
                for result in results:
                    if result.get("status") in {"skipped", "interrupted", "timedOut", "failed"}:
                        raise ValueError("Playwright journey did not pass")
                    attachments = [
                        a
                        for a in result.get("attachments") or []
                        if a.get("name") == "supergauge-runtime"
                    ]
                    if len(attachments) != 1:
                        raise ValueError(
                            "Playwright results require supergauge-runtime listener attachment"
                        )
                    runtime = json.loads(base64.b64decode(attachments[0]["body"], validate=True))
                    for field in ("page_errors", "console_errors", "failed_requests"):
                        if (
                            not isinstance(runtime, dict)
                            or not _integer(runtime.get(field))
                            or runtime[field] < 0
                        ):
                            raise ValueError(f"invalid runtime counter {field}")
                        stats[field] += runtime[field]
            walk(suite.get("suites") or [])

    walk(data["suites"])
    return stats
