"""Optional real-Chromium checks for the generated SuperGauge runtime fixture.

Set SUPERQODE_PLAYWRIGHT_NODE_MODULES to a directory containing @playwright/test
and install Chromium with Playwright before running these checks.
"""

from __future__ import annotations

import http.server
import os
from pathlib import Path
import subprocess
import threading

import pytest

from superqode.quorum.scaffold import PLAYWRIGHT_FIXTURE_TS


class _Application(http.server.BaseHTTPRequestHandler):
    pending = threading.Event()

    def do_GET(self):  # noqa: N802
        if self.path == "/pending":
            self.send_response(200)
            self.send_header("Content-Length", "1000")
            self.end_headers()
            self.wfile.flush()
            self.pending.wait(10)
            return
        if self.path in {"/download", "/broken-download"}:
            self.send_response(200)
            self.send_header("Content-Disposition", 'attachment; filename="report.json"')
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "1000" if "broken" in self.path else "2")
            self.end_headers()
            self.wfile.write(b"{}")
            self.close_connection = True
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b'<html><body><a href="/download">Download</a></body></html>')

    def log_message(self, *args):
        pass


@pytest.mark.parametrize("scenario", ["download", "aborted-fetch", "broken-download"])
def test_generated_fixture_distinguishes_downloads_from_network_failures(tmp_path, scenario):
    modules_path = os.environ.get("SUPERQODE_PLAYWRIGHT_NODE_MODULES")
    if not modules_path:
        pytest.skip("Requires a real Playwright installation and Chromium")
    modules = Path(modules_path).resolve()
    cli = modules / "@playwright/test/cli.js"
    if not cli.is_file():
        pytest.fail(f"Playwright CLI is missing: {cli}")
    (tmp_path / "node_modules").symlink_to(modules, target_is_directory=True)
    (tmp_path / "supergauge.fixture.ts").write_text(PLAYWRIGHT_FIXTURE_TS)
    (tmp_path / "playwright.config.ts").write_text(
        "export default { workers: 1, retries: 0, timeout: 15000, "
        "reporter: 'list', use: { headless: true } };"
    )
    pending = threading.Event()
    # Each parameter has its own server and release event.
    handler_type = type("Application", (_Application,), {"pending": pending})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_type)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f"http://127.0.0.1:{server.server_port}"
    action = {
        "download": "const event = page.waitForEvent('download'); await page.click('a'); "
        "const download = await event; expect(await download.failure()).toBeNull();",
        "aborted-fetch": "await page.evaluate(async () => { const controller = new AbortController(); "
        "const response = await fetch('/pending', {signal: controller.signal}); "
        "const body = response.text().catch(() => {}); controller.abort(); await body; });",
        "broken-download": "const event = page.waitForEvent('download'); "
        "await page.evaluate(() => { location.href = '/broken-download'; }); "
        "const download = await event; expect(await download.failure()).not.toBeNull();",
    }[scenario]
    (tmp_path / "network.spec.ts").write_text(
        "import { test, expect } from './supergauge.fixture';\n"
        f"test('{scenario}', async ({{page, supergaugeErrors}}) => {{ "
        f"await page.goto('{origin}'); {action} "
        "await page.waitForTimeout(200); });"
    )
    try:
        result = subprocess.run(
            ["node", str(cli), "test"],
            cwd=tmp_path,
            env={**os.environ, "SUPERGAUGE_PROOF_DIR": str(tmp_path / "proof")},
            capture_output=True,
            text=True,
            timeout=60,
        )
        output = result.stdout + result.stderr
        if scenario == "download":
            assert result.returncode == 0, output
        else:
            assert result.returncode != 0, output
            assert "Failed network request(s)" in output, output
    finally:
        pending.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
