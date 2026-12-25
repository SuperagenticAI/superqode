"""Tests for SuperGauge real-app verification runners and native-CLI Quorum engine."""

from __future__ import annotations

import http.server
import json
import socketserver
import subprocess
import threading
from pathlib import Path

from click.testing import CliRunner

from superqode.commands.quorum import quorum, verify_cmd
from superqode.gauge.runners import (
    AccessibilitySuiteConfig,
    ApiCheck,
    ApiSuiteConfig,
    BrowserSuiteConfig,
    ContractSuiteConfig,
    MobileSuiteConfig,
    TargetConfig,
    VerifyConfig,
    check_tests_preserved,
    load_verify_config,
    run_verification_suite,
    seal_tests,
    verify_test_seal,
)
from superqode.quorum import (
    Ballot,
    BlockingIssue,
    QuorumSpec,
    approve_proposal,
    author_blind_tests,
    evaluate_quorum,
    parse_ballot_from_text,
    run_doctor,
    run_quorum_review,
    run_quorum_verify,
    scaffold_qa_stack,
)


class _LiveHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        if self.path == "/health":
            body = json.dumps({"status": "ok", "version": "1.0"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/admin":
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b"unauthorized")
        elif self.path == "/boom":
            self.send_response(500)
            self.end_headers()
            self.wfile.write(b"internal error")
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):  # noqa: A002
        return


def _start_live_server():
    server = socketserver.TCPServer(("127.0.0.1", 0), _LiveHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


def test_ballot_parsing_and_quorum_policies():
    raw_ok = """```json
    {
      "verdict": "APPROVE",
      "blocking_issues": [{"severity": "low", "location": "app.py:10", "rationale": "minor style"}],
      "proposed_edits": [],
      "summary": "Looks solid"
    }
    ```"""
    b1 = parse_ballot_from_text("claude", "review", 1, raw_ok)
    b2 = Ballot(
        member_id="codex",
        phase="review",
        round_num=1,
        verdict="APPROVE",
        blocking_issues=[BlockingIssue("low", "app.py:12", "docstring nit")],
        summary="Approved with minor nit",
    )

    # severity-gated allows APPROVE with low advisory notes
    dec_sg = evaluate_quorum([b1, b2], policy="severity-gated")
    assert dec_sg.consensus_reached is True
    assert dec_sg.verdict == "APPROVE"
    assert len(dec_sg.advisory_notes) == 2

    # explicit REQUEST_CHANGES blocks even when only low-severity issues are attached (Q0-B1)
    b2_req = Ballot(
        member_id="codex",
        phase="review",
        round_num=1,
        verdict="REQUEST_CHANGES",
        blocking_issues=[BlockingIssue("low", "app.py:12", "docstring nit")],
        summary="Please fix docstring",
    )
    dec_req = evaluate_quorum([b1, b2_req], policy="severity-gated")
    assert dec_req.consensus_reached is False
    dec_un = evaluate_quorum([b1, b2_req], policy="unanimous")
    assert dec_un.consensus_reached is False

    # critical issue blocks severity-gated
    b3 = Ballot(
        member_id="gemini",
        phase="review",
        round_num=1,
        verdict="REQUEST_CHANGES",
        blocking_issues=[BlockingIssue("critical", "api.py:42", "auth bypass")],
        summary="Auth bypass",
    )
    dec_crit = evaluate_quorum([b1, b3], policy="severity-gated")
    assert dec_crit.consensus_reached is False
    assert dec_crit.blocking_count == 1


def test_blind_round_1_and_anonymized_round_2(tmp_path: Path):
    prompts_seen: list[tuple[str, str]] = []

    def fake_invoker(member: str, prompt: str, cwd: Path, timeout_s: int) -> str:
        prompts_seen.append((member, prompt))
        if "Round 1" in prompt:
            # Round 1 must NOT contain peer notes
            assert "ANONYMIZED PEER BALLOTS" not in prompt
            if member == "codex":
                return json.dumps(
                    {
                        "verdict": "REQUEST_CHANGES",
                        "blocking_issues": [
                            {
                                "severity": "high",
                                "location": "checkout.py:88",
                                "rationale": "missing 401 check",
                            }
                        ],
                        "summary": "Missing auth check",
                    }
                )
            return json.dumps({"verdict": "APPROVE", "blocking_issues": [], "summary": "LGTM"})
        # Round 2 MUST contain anonymized peer labels, never raw vendor names
        assert "Reviewer A" in prompt and "Reviewer B" in prompt
        assert "codex ->" not in prompt
        return json.dumps({"verdict": "APPROVE", "blocking_issues": [], "summary": "Resolved"})

    spec = QuorumSpec(members=["claude", "codex"], policy="severity-gated", max_review_rounds=2)
    result = run_quorum_review(tmp_path, spec, diff_text="+const x = 1;", invoker=fake_invoker)

    assert result.model_diverse is True
    assert result.rounds_executed == 2
    # Unresolved Round 1 high blocker on the same unchanged candidate cannot vanish in Round 2 (Q0-B1).
    assert result.decision is not None and result.decision.consensus_reached is False
    assert result.decision.blocking_count == 1
    assert (result.run_dir / "state.json").exists()


def test_live_verification_suite_all_layers_and_supergauge_record(tmp_path: Path):
    server, base_url = _start_live_server()
    try:
        proof_dir = tmp_path / ".superqode" / "verify-proof" / "browser"
        proof_dir.mkdir(parents=True, exist_ok=True)
        (proof_dir / "checkout.png").write_bytes(b"fakepngbytes")

        pw_report = tmp_path / "pw-report.json"
        pw_report.write_text(
            json.dumps(
                {"suites": [{"specs": [{"ok": True, "tests": [{"results": [{"errors": []}]}]}]}]}
            ),
            encoding="utf-8",
        )
        a11y_report = tmp_path / "a11y-report.json"
        a11y_report.write_text(
            json.dumps(
                {
                    "critical_violations": 0,
                    "serious_violations": 0,
                    "unlabeled_interactive_controls": 0,
                }
            ),
            encoding="utf-8",
        )

        cfg = VerifyConfig(
            project_name="demo-saas",
            target=TargetConfig(base_url=base_url),
            api=ApiSuiteConfig(
                enabled=True,
                checks=[
                    ApiCheck(
                        id="health",
                        method="GET",
                        path="/health",
                        expect_status=200,
                        expect_json_keys=["status"],
                    ),
                    ApiCheck(id="auth-boundary", method="GET", path="/admin", expect_status=401),
                ],
            ),
            contract=ContractSuiteConfig(
                enabled=True, engine="pact", command="python3 -c \"print('pact ok')\""
            ),
            browser=BrowserSuiteConfig(
                enabled=True,
                engine="playwright",
                command="python3 -c \"print('pw ok')\"",
                report_path="pw-report.json",
            ),
            mobile=MobileSuiteConfig(
                enabled=True,
                platform="ios",
                engine="xcuitest",
                command="python3 -c \"print('xcuitest ok')\"",
            ),
            accessibility=AccessibilitySuiteConfig(
                enabled=True,
                scope="human+agent",
                command="python3 -c \"print('a11y ok')\"",
                report_path="a11y-report.json",
            ),
        )

        def ok_invoker(member: str, prompt: str, cwd: Path, timeout_s: int) -> str:
            return json.dumps({"verdict": "APPROVE", "blocking_issues": [], "summary": "Verified"})

        import shlex
        import sys

        summaries = {
            "contract": {"contracts_verified": 1, "breaking_changes": 0},
            "browser": {
                "journeys_passed": 1,
                "journeys_total": 1,
                "page_errors": 0,
                "console_errors": 0,
                "failed_requests": 0,
            },
            "mobile": {"tests_passed": 1, "tests_total": 1, "crashes": 0},
            "accessibility": {
                "checks_total": 1,
                "critical_violations": 0,
                "unlabeled_interactive_controls": 0,
            },
        }
        for name, summary in summaries.items():
            summary.update(format="supergauge.layer-result/1", layer=name)
            script = tmp_path / f"{name}-adapter.py"
            script.write_text(
                "import os, json\nfrom pathlib import Path\n"
                + f"Path(os.environ['SUPERGAUGE_RESULT_PATH']).write_text(json.dumps({summary!r}))\n"
                + (
                    "proof=Path(os.environ['SUPERGAUGE_PROOF_DIR']); proof.mkdir(parents=True, exist_ok=True); (proof/'journey.png').write_bytes(b'proof')\n"
                    if name in {"browser", "mobile"}
                    else ""
                )
            )
            suite = getattr(cfg, name)
            suite.report_path = f"{name}-result.json"
            suite.command = f"{shlex.quote(sys.executable)} {script.name}"
        seal_tests(tmp_path, ["*.py"], actor="test-reviewer")
        spec = QuorumSpec(members=["claude", "codex"], policy="severity-gated")
        q_res = run_quorum_verify(tmp_path, spec, cfg, diff_text="+ok", invoker=ok_invoker)

        assert q_res.verification is not None
        assert q_res.verification.passed is True
        record = q_res.verification.record
        assert record["profile"]["id"] == "sg/app-verification"
        assert record["decision"]["verdict"] == "hold"

        measure_ids = {m["id"] for m in record["measures"]}
        gate_ids = {g["id"] for g in record["gates"]}
        assert {
            "verification.tests_preserved",
            "verification.api_contracts",
            "verification.contract_tests",
            "verification.browser_e2e",
            "verification.mobile_e2e",
            "verification.accessibility",
            "verification.visual_proof",
        }.issubset(measure_ids)
        # Uncalibrated Quorum stays linked outside `measures` & `gates` to preserve L3 conformance (Q0-B5).
        assert "assurance.quorum_review" not in measure_ids
        assert "assurance.quorum_review" not in gate_ids
        assert record.get("quorum_receipt", {}).get("run_id") == q_res.run_id
        assert "verification.contract_tests" in gate_ids
        assert (
            q_res.verification.record_path is not None and q_res.verification.record_path.exists()
        )
        assert (
            q_res.verification.html_report_path is not None
            and q_res.verification.html_report_path.exists()
        )
        assert (
            q_res.verification.pr_summary_path is not None
            and q_res.verification.pr_summary_path.exists()
        )
        html_text = q_res.verification.html_report_path.read_text(encoding="utf-8")
        assert "Cross-Model Quorum Ballots" in html_text
        assert "data:image/png;base64," in html_text
        md_text = q_res.verification.pr_summary_path.read_text(encoding="utf-8")
        assert "SuperGauge Verification Gate" in md_text
    finally:
        server.shutdown()
        server.server_close()


def test_live_api_catches_500_server_error(tmp_path: Path):
    server, base_url = _start_live_server()
    try:
        cfg = VerifyConfig(
            project_name="broken-api",
            target=TargetConfig(base_url=base_url),
            api=ApiSuiteConfig(
                enabled=True,
                checks=[ApiCheck(id="boom", method="GET", path="/boom", expect_status=200)],
            ),
        )
        run = run_verification_suite(tmp_path, cfg)
        assert run.passed is False
        assert run.record["decision"]["verdict"] == "reject"
    finally:
        server.shutdown()
        server.server_close()


def test_preserved_tests_detects_skip_tampering(tmp_path: Path):
    subprocess.run(["git", "init"], cwd=str(tmp_path), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=str(tmp_path), check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=str(tmp_path), check=True)

    spec_file = tmp_path / "e2e" / "test_checkout.py"
    spec_file.parent.mkdir(parents=True)
    spec_file.write_text("def test_checkout(): assert True\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(tmp_path), check=True)
    subprocess.run(
        ["git", "commit", "-m", "init"], cwd=str(tmp_path), check=True, capture_output=True
    )

    seal_tests(tmp_path, ["e2e/**", "**/test_*.py"], actor="test-reviewer")
    # A skipped test still changes the sealed baseline.
    spec_file.write_text(
        "import pytest\n@pytest.mark.skip\ndef test_checkout(): assert True\n", encoding="utf-8"
    )
    res = check_tests_preserved(tmp_path, ["e2e/**", "**/test_*.py"])
    assert res.passed is False
    assert "unauthorized edits" in res.summary


def test_cli_init_and_verify(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    res_init = runner.invoke(quorum, ["init"])
    assert res_init.exit_code == 0
    assert (tmp_path / ".superqode" / "quorum.yaml").exists()
    assert (tmp_path / ".superqode" / "verify.yaml").exists()

    cfg = load_verify_config(tmp_path / ".superqode" / "verify.yaml")
    assert cfg.profile == "sg/app-verification"

    # Run standalone `sq verify` against a live local server
    server, base_url = _start_live_server()
    try:
        (tmp_path / ".superqode" / "verify.yaml").write_text(
            f"project_name: cli-app\ntarget:\n  base_url: {base_url}\napi:\n  enabled: true\n  checks:\n    - id: health\n      path: /health\n      expect_status: 200\n",
            encoding="utf-8",
        )
        (tmp_path / "api-assertions.py").write_text("# reviewed live API assertions\n")
        seal_tests(tmp_path, ["*.py"], actor="test-reviewer")
        res_verify = runner.invoke(verify_cmd, [])
        assert res_verify.exit_code == 0
        assert "SuperGauge Verdict: HOLD" in res_verify.output
    finally:
        server.shutdown()
        server.server_close()


def test_human_seal_blocks_agent_cheating_and_author_proposal_approval(tmp_path: Path):
    # 1. Scaffold Python browser, contract, MCP and CI templates
    written = scaffold_qa_stack(
        tmp_path, stacks=["web", "pact", "a11y"], include_mcp=True, include_ci=True
    )
    assert "e2e/supergauge_fixture.py" in written
    assert "contracts/test_api.py" in written
    assert ".mcp.json" in written
    assert ".claude/commands/quorum-verify.md" in written
    assert ".github/workflows/supergauge-verify.yml" in written

    # 2. Human seals the test & Pact contract baseline
    patterns = VerifyConfig().preserved_paths
    seal_payload = seal_tests(tmp_path, patterns, actor="Shashi <qa@example.com>")
    assert "contracts/test_api.py" in seal_payload["files"]
    assert verify_test_seal(tmp_path).passed is True

    # 3. Simulate an AI coding agent secretly modifying the Pact contract to cheat
    pact_file = tmp_path / "contracts" / "test_api.py"
    original_pact = pact_file.read_text(encoding="utf-8")
    pact_file.write_text("# weakened by agent\n", encoding="utf-8")

    # Deterministic SuperGauge preservation gate MUST catch the tamper and REJECT
    preserved = check_tests_preserved(tmp_path, patterns)
    assert preserved.passed is False
    assert "unauthorized edits" in preserved.summary

    # Restore original pact file -> passes again
    pact_file.write_text(original_pact, encoding="utf-8")
    assert check_tests_preserved(tmp_path, patterns).passed is True

    # 4. Independent agent proposes a new test via `author_blind_tests` (staged only, NEVER modifies repo!)
    def fake_author(member: str, prompt: str, cwd: Path, timeout_s: int) -> str:
        return json.dumps(
            {
                "summary": "Add checkout E2E regression test",
                "files": [
                    {
                        "path": "e2e/test_checkout.py",
                        "rationale": "Verifies real checkout flow without mocks",
                        "content": "from urllib.request import urlopen\ndef test_checkout():\n    with urlopen('http://127.0.0.1:3000/checkout') as result:\n        assert result.status == 200\n",
                    }
                ],
            }
        )

    proposal = author_blind_tests(
        tmp_path, author_member="codex", diff_text="+checkout()", invoker=fake_author
    )
    assert not (
        tmp_path / "e2e" / "test_checkout.py"
    ).exists()  # Guardrail: NOT written to repo yet!
    assert (proposal.proposal_dir / "files" / "e2e" / "test_checkout.py").exists()

    # 5. Human explicitly approves & promotes the proposal -> file enters repo AND is sealed!
    outcome = approve_proposal(tmp_path, proposal.proposal_id, actor="Shashi <qa@example.com>")
    assert "e2e/test_checkout.py" in outcome["promoted_files"]
    assert (tmp_path / "e2e" / "test_checkout.py").exists()
    seal_after = verify_test_seal(tmp_path)
    assert seal_after.passed is True
    assert seal_after.checked_count >= 3

    # 6. Doctor reports healthy seal + MCP
    checks = {c.name: c for c in run_doctor(tmp_path)}
    assert checks["Python QA MCP (.mcp.json)"].ok is True
    assert checks["Human Test & Contract Seal"].ok is True


def test_subscription_only_guardrail_and_global_cli_registry():
    from superqode.quorum.adapters import (
        NATIVE_CLI_COMMANDS,
        detect_exposed_api_keys,
        subscription_only_env,
    )

    expected_members = {
        "antigravity",
        "gemini",
        "grok",
        "codex",
        "claude",
        "copilot",
        "kiro",
        "muse",
        "junie",
        "opencode",
        "amp",
        "droid",
        "qoder",
        "qwen",
        "kimi",
        "mcode",
        "zcode",
    }
    assert expected_members == set(NATIVE_CLI_COMMANDS.keys())
    assert "vibe" not in NATIVE_CLI_COMMANDS
    assert "auggie" not in NATIVE_CLI_COMMANDS

    fake_env = {
        "PATH": "/usr/bin",
        "OPENAI_API_KEY": "sk-test-123",
        "ANTHROPIC_API_KEY": "sk-ant-456",
        "HOME": "/tmp",
    }
    exposed = detect_exposed_api_keys(fake_env)
    assert exposed == ["ANTHROPIC_API_KEY", "OPENAI_API_KEY"]

    clean_env = subscription_only_env(fake_env)
    assert "OPENAI_API_KEY" not in clean_env
    assert "ANTHROPIC_API_KEY" not in clean_env
    assert clean_env["PATH"] == "/usr/bin"
