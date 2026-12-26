"""Trusted CI entry point for coding-agent and Factory browser acceptance."""

import argparse
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import sys
import time

ORIGIN = "https://candidate.invalid/"


def run_case(browser, html, case):
    """A new origin store for each journey. No candidate filesystem or HTTP server."""
    context = browser.new_context(service_workers="block")
    errors = []
    try:

        def route(request):
            if request.request.url != ORIGIN or not request.request.is_navigation_request():
                errors.append("unexpected_request")
                return request.abort()
            request.fulfill(
                body=html,
                content_type="text/html; charset=utf-8",
                headers={
                    "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'"
                },
            )

        context.route("**/*", route)
        page = context.new_page()
        page.set_default_timeout(4000)
        page.on("pageerror", lambda _error: errors.append("page_error"))
        page.on("requestfailed", lambda _request: errors.append("request_failed"))
        page.on(
            "console", lambda msg: errors.append("console_error") if msg.type == "error" else None
        )
        page.goto(ORIGIN)
        output = page.get_by_test_id(case["output"])

        def matches():
            return output.is_visible() and output.inner_text().strip() == case["value"]

        # The same assertion must fail before any input in a clean context.
        before = matches()
        page.get_by_test_id(case["input"]).fill(case["value"])
        page.get_by_test_id(case["button"]).click()
        page.reload()
        output.wait_for(state="attached")
        passed = matches()
        image = page.screenshot(timeout=4000)
        if errors or page.url != ORIGIN:
            raise RuntimeError("Browser execution was not clean")
        return not before, passed, image
    finally:
        context.close()


def application(sg, expected, policy, results, issued, engine):
    proofs = [r["proof"] for r in results]
    measures = [
        {"id": sg.PRESERVED, "value": True},
        {
            "id": "verification.browser_e2e",
            "value": True,
            "engine": engine,
            "journeys_total": len(results),
            "journeys_passed": len(results),
            "page_errors": 0,
            "console_errors": 0,
            "failed_requests": 0,
            "artifact_digests": proofs,
        },
        {"id": "verification.visual_proof", "value": True, "artifact_digests": proofs},
    ]
    probe = "empty-store"
    return {
        "supergauge": "0.1",
        "record_id": "aqr_" + sg.digest(expected)[7:31],
        "emitted_at": datetime.fromtimestamp(issued, timezone.utc).isoformat(),
        "profile": {"id": "sg/app-verification", "version": "0.2", "tier": "T1"},
        "subject": {
            "agent": "superqode-acceptance",
            "harness_digest": expected["policy"],
            "code_digest": expected["build"],
            "authority": {"grant_digest": expected["policy"], "sandbox": "chromium"},
            "candidate": {"id": expected["candidate_id"], "digest": expected["candidate"]},
        },
        "task_set": {
            "manifest_digest": policy["suite"],
            "held_in": 0,
            "held_out": len(results),
            "sealed": True,
            "canary_ids": [probe],
        },
        "verification": {
            "config_digest": expected["policy"],
            "baseline_digest": policy["baseline"],
            "required_layers": ["browser"],
            "omitted_layers": policy["omitted"],
            "evidence_manifest_digest": sg.digest(results),
        },
        "measures": measures,
        "gates": [{"id": m["id"], "source": "native", "result": "pass"} for m in measures],
        "assurance": {
            "evaluator_independent": True,
            "evidence": {
                "ledger": "receipt.json#results",
                "format": "superqode.browser/1",
                "events": len(results),
                "replayable": False,
            },
            "integrity": {
                "metric_custody": "external",
                "hermetic_workspace": True,
                "canaries": [{"id": probe, "expected": "fail", "observed": "fail"}],
            },
        },
        "decision": {
            "actor": "superqode-acceptance",
            "verdict": "ship",
            "rationale": "All protected browser journeys passed on the approved suite.",
        },
    }


def run(sg, root, key, profile, chromium):
    from playwright.sync_api import sync_playwright

    expected, policy, suite = sg.preflight(root, int(time.time()))
    sg.require(expected["profile"] == profile, "wrong_entry_point")
    html = (root / "index.html").read_bytes()
    sg.require(sg.sha(html) == expected["build"], "wrong_build")
    sg.require(not (root / "receipt.json").exists(), "reused_run")
    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=chromium, chromium_sandbox=True, env={"LANG": "C.UTF-8"}
        )
        try:
            for index, case in enumerate(suite):
                sg.require(
                    set(case) == {"id", "input", "button", "output", "value"}
                    and all(isinstance(v, str) and v.strip() for v in case.values()),
                    "invalid_case",
                )
                control, passed, image = run_case(browser, html, case)
                sg.require(control, "invalid_control")
                sg.require(passed, "browser_failed")
                with (root / f"proof-{index}.png").open("xb") as proof:
                    proof.write(image)
                results.append({"id": case["id"], "passed": passed, "proof": sg.sha(image)})
            engine = "chromium-" + browser.version
        finally:
            browser.close()
    issued = int(time.time())
    app = application(sg, expected, policy, results, issued, engine)
    sg.validate_record(app, "sg/app-verification", expected)
    receipt = {
        "context": sg.digest(expected),
        "issued": issued,
        "control": "fail",
        "results": results,
        "application": app,
    }
    envelope = sg.signed("receipt/1", receipt, key)
    sg.authenticate("receipt/1", envelope, expected["verifier_key"])
    with (root / "receipt.json").open("x") as dest:
        json.dump(envelope, dest)
    verified = sg.verify(root, int(time.time()))
    # Only this projection leaves the verifier. The consumer pins expected.json separately.
    certificate = sg.signed(
        "acceptance/1",
        {
            "context": sg.digest(expected),
            "issued": issued,
            "expires": min(policy["expires"], issued + 900),
            "receipt": verified,
        },
        key,
    )
    with (root / "acceptance.json").open("x") as dest:
        json.dump(certificate, dest)
    return verified


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=["sg/coding-agent", "sg/software-factory"])
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--checker", required=True, type=Path, help="trusted SuperGauge conformance directory"
    )
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--chromium", help="trusted system Chromium executable")
    args = parser.parse_args(argv)
    sys.path.insert(0, str(args.checker.resolve()))
    try:
        sg = importlib.import_module("independent")
        try:
            receipt = run(sg, args.root, args.key, args.profile, args.chromium)
        except sg.Blocked as exc:
            print(json.dumps({"result": "hold", "reason": str(exc)}))
            return 1
        print(json.dumps({"result": "pass", "receipt": receipt}))
        return 0
    except Exception:
        print(json.dumps({"result": "hold", "reason": "verifier_unavailable"}))
        return 1
    finally:
        sys.path.pop(0)


if __name__ == "__main__":
    raise SystemExit(main())
