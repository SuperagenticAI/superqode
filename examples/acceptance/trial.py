"""Shadow comparison only. E2E gets synthetic fixtures and no signing credentials."""

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def trial(html, cases, endpoint=None):
    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/" else 204)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            if self.path == "/":
                self.wfile.write(html)

        def log_message(self, *args):
            pass

    with tempfile.TemporaryDirectory() as d, ThreadingHTTPServer(("127.0.0.1", 0), Page) as server:
        work = Path(d)
        for file in ("e2e.config.ts", "notes.e2e.ts", "package.json"):
            shutil.copy(ROOT / file, work)
        (work / "node_modules").symlink_to(ROOT / "node_modules", target_is_directory=True)
        (work / "cases.json").write_text(json.dumps(cases))
        env = dict(
            PATH=os.environ["PATH"],
            HOME=d,
            CI="1",
            E2E_TELEMETRY_DISABLED="1",
            TRIAL_URL=f"http://127.0.0.1:{server.server_port}",
        )
        if endpoint:
            env["TRIAL_CDP"] = endpoint
        threading.Thread(target=server.serve_forever, daemon=True).start()
        start = time.monotonic()
        try:
            result = subprocess.run(
                [
                    work / "node_modules/.bin/e2e",
                    "run",
                    "--no-cache",
                    "--workers",
                    "1",
                    "--retries",
                    "0",
                    "--reporter",
                    "list",
                ],
                env=env,
                cwd=d,
                timeout=60,
            )
            report = json.loads((work / ".e2e/report.json").read_text())
            run = report["run"]
            summary = run["summary"]
            if (
                not cases
                or run["errors"]
                or result.returncode != run["exitCode"]
                or not all(
                    summary[key] == len(cases) for key in ("selected", "executed", "discovered")
                )
                or any(summary[key] for key in ("flaky", "skipped", "interrupted"))
                or summary["passed"] + summary["failed"] != len(cases)
                or bool(summary["failed"]) != bool(result.returncode)
            ):
                raise RuntimeError("Incomplete or inconsistent E2E run")
            return result.returncode, round(time.monotonic() - start, 2)
        finally:
            server.shutdown()


def compare():
    import argparse
    from playwright.sync_api import sync_playwright
    from superqode.acceptance import run_case

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    html = (ROOT / "notes.html").read_bytes()
    cases = json.loads((ROOT / "cases.json").read_text())
    sandbox = os.getenv("SQ_FIXTURE_CONTAINER") != "1"
    rows = []
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as temp:
        # Dedicated CDP session for this synthetic fixture only.
        browser = pw.chromium.launch_persistent_context(
            temp,
            headless=True,
            executable_path=shutil.which("chromium"),
            chromium_sandbox=sandbox,
            args=["--remote-debugging-port=0"],
        )
        try:
            port = (Path(temp) / "DevToolsActivePort").read_text().splitlines()[0]
            for name, body in [
                ("saved", html),
                ("lost", (ROOT / "lost.html").read_bytes()),
            ]:
                start = time.monotonic()
                outcomes = [run_case(browser.browser, body, case)[:2] for case in cases]
                seconds = round(time.monotonic() - start, 2)
                code, duration = trial(body, cases, f"http://127.0.0.1:{port}")
                if not all(control for control, _ in outcomes) or not (
                    all(ok for _, ok in outcomes) == (code == 0) == (name == "saved")
                ):
                    raise RuntimeError("Runner disagreement")
                rows.append(
                    dict(
                        scenario=name,
                        verdict="blocked" if code else "passed",
                        playwright_seconds=seconds,
                        e2e_seconds=duration,
                    )
                )
        finally:
            browser.close()
    args.output.write_text(json.dumps({"sandbox": sandbox, "trials": rows}, indent=2))


if __name__ == "__main__":
    compare()
