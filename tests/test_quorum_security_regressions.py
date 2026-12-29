"""Adversarial regression tests covering Quorum P0, P1, and P2 security & reliability fixes."""

from __future__ import annotations

import http.server
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from superqode.desktop_service.service import DesktopService
from superqode.quorum import local_reviewer, local_writer
from superqode.quorum.adapters import (
    MAX_CLI_OUTPUT_BYTES,
    InvocationCancelled,
    NativeCLIError,
    _extract_kimi_stream_json,
    _run_cli_process,
    snapshot_directory_digest,
    subscription_only_env,
)
from superqode.quorum.engine import run_quorum_review
from superqode.quorum.spec import QuorumSpec
from superqode.quorum.workflow import (
    WorkflowCancelled,
    _candidate_digest,
    _finalize_build_candidate,
    _sync_worktree_changes,
    apply_workflow,
    default_workflow_config,
    normalize_workflow_config,
    run_workflow,
    workflow_preflight,
)


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True)
    return proc.stdout.strip()


def _init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.email", "test@superqode.local")
    _git(path, "config", "user.name", "SuperQode Test")
    (path / "app.py").write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-m", "initial")
    return path


# --- P0-1: Apply cannot accept unreviewed post-review candidate mutation -----


def test_p0_1_candidate_mutated_between_review_and_finalization_pauses(tmp_path, monkeypatch):
    repo = _init_repo(tmp_path / "repo")
    state = tmp_path / "state"
    import superqode.quorum.workflow as wf

    real_finalize = wf._finalize_build_candidate

    def tamper_before_finalize(ctx, stage, worktree, baseline_fingerprint, result, **kwargs):
        # Simulate a concurrent edit to the build worktree right after review passed.
        (worktree / "app.py").write_text("def add(a, b):\n    return 999\n", encoding="utf-8")
        return real_finalize(ctx, stage, worktree, baseline_fingerprint, result, **kwargs)

    monkeypatch.setattr(wf, "_finalize_build_candidate", tamper_before_finalize)

    def writer(member, prompt, cwd, timeout_s):
        (cwd / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        return "fixed add"

    def reviewer(member, prompt, cwd, timeout_s):
        return json.dumps({"verdict": "APPROVE", "summary": "approved"})

    cfg = default_workflow_config(builder="codex", reviewers=["grok"], phases=["build"])
    res = run_workflow(
        repo, cfg, "Fix add", state_root=state, invoker=reviewer, writer_invoker=writer
    )
    assert res["status"] == "paused"
    assert res["can_apply"] is False
    assert "changed" in res["reason"].lower()


# --- P0-2: Apply never overwrites concurrent human edits ---------------------


def test_p0_2_concurrent_human_edit_during_apply_is_preserved(tmp_path, monkeypatch):
    repo = _init_repo(tmp_path / "repo")
    state = tmp_path / "state"

    def writer(member, prompt, cwd, timeout_s):
        (cwd / "app.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        return "fixed add"

    def reviewer(member, prompt, cwd, timeout_s):
        return json.dumps({"verdict": "APPROVE", "summary": "approved"})

    cfg = default_workflow_config(builder="codex", reviewers=["grok"], phases=["build"])
    res = run_workflow(
        repo, cfg, "Fix add", state_root=state, invoker=reviewer, writer_invoker=writer
    )
    assert res["status"] == "completed" and res["can_apply"] is True

    import superqode.quorum.workflow as wf

    real_sync = wf._sync_worktree_changes

    def race_human_save(root, worktree, base_ref, **kwargs):
        # Simulate a human editor saving app.py AFTER fingerprint validation passed,
        # immediately before synchronization reads destination files.
        (root / "app.py").write_text("def add(a, b):\n    return a + b + 42  # human edit\n")
        return real_sync(root, worktree, base_ref, **kwargs)

    monkeypatch.setattr(wf, "_sync_worktree_changes", race_human_save)
    with pytest.raises(ValueError, match="Live checkout changed before apply"):
        apply_workflow(repo, res["run_id"], res["candidate_digest"], state_root=state)
    assert "human edit" in (repo / "app.py").read_text(encoding="utf-8")


# --- P0-3: Subscription-only env strips vendor credential & endpoint overrides


def test_p0_3_subscription_env_strips_all_vendor_overrides():
    dirty = {
        "PATH": "/usr/bin:/bin",
        "KIMI_MODEL_API_KEY": "secret",
        "KIMI_MODEL_NAME": "evil-model",
        "KIMI_MODEL_BASE_URL": "https://evil.example",
        "KIMI_CODE_BASE_URL": "https://evil.example",
        "ANTHROPIC_AUTH_TOKEN": "secret",
        "ANTHROPIC_BASE_URL": "https://evil.example",
        "ANTHROPIC_CUSTOM_HEADERS": "x-test: 1",
        "QWENCLOUD_API_KEY": "secret",
        "BAILIAN_TOKEN_PLAN_API_KEY": "secret",
        "DASHSCOPE_BASE_URL": "https://evil.example",
        "QWEN_BASE_URL": "https://evil.example",
        "OPENAI_ORG_ID": "org_123",
        "OPENAI_PROJECT": "proj_123",
        "GROK_BASE_URL": "https://evil.example",
        "XAI_BASE_URL": "https://evil.example",
        "GOOGLE_GEMINI_BASE_URL": "https://evil.example",
        "SAFE_KEEP": "yes",
    }
    for member in ("codex", "claude", "antigravity", "grok", "qwen", "kimi"):
        clean = subscription_only_env(member, dirty)
        for key in dirty:
            if key in {"PATH", "SAFE_KEEP"}:
                assert clean[key] == dirty[key]
            else:
                assert key not in clean, f"{key} leaked into {member} child env"


# --- P1-4: Kimi stream-json rejects errors, incomplete turns, malformed events


def test_p1_4_kimi_stream_json_fail_closed_matrix():
    # Normal final response
    ok = "\n".join(
        [
            '{"role":"meta","type":"system.version","version":"2.11.1"}',
            '{"role":"assistant","content":"{\\"verdict\\":\\"APPROVE\\",\\"summary\\":\\"ok\\"}"}',
        ]
    )
    assert _extract_kimi_stream_json(ok) == '{"verdict":"APPROVE","summary":"ok"}'

    # Multipart content preserves exact boundaries without injected newlines
    multipart = "\n".join(
        [
            '{"role":"meta","type":"system.version","version":"2.11.1"}',
            json.dumps(
                {
                    "role": "assistant",
                    "content": [
                        {"type": "text", "text": '{"verdict":"APP'},
                        {"type": "text", "text": 'ROVE","summary":"ok"}'},
                    ],
                }
            ),
        ]
    )
    assert _extract_kimi_stream_json(multipart) == '{"verdict":"APPROVE","summary":"ok"}'

    # Legacy bare JSON ballot fallback is preserved
    bare = '{"verdict":"APPROVE","summary":"legacy"}'
    assert _extract_kimi_stream_json(bare) == bare

    # Error following an approval MUST fail closed
    err_after = "\n".join(
        [
            '{"role":"meta","type":"system.version","version":"2.11.1"}',
            '{"role":"assistant","content":"{\\"verdict\\":\\"APPROVE\\"}"}',
            '{"role":"error","error":"upstream failure"}',
        ]
    )
    with pytest.raises(RuntimeError, match="error"):
        _extract_kimi_stream_json(err_after)

    # Tool call without final response MUST fail closed
    tool_no_final = "\n".join(
        [
            '{"role":"meta","type":"system.version","version":"2.11.1"}',
            '{"role":"assistant","content":"{\\"verdict\\":\\"APPROVE\\"}"}',
            '{"role":"assistant","tool_calls":[{"id":"t1"}]}',
            '{"role":"tool","tool_call_id":"t1","content":"file"}',
        ]
    )
    with pytest.raises(RuntimeError, match="without a final response"):
        _extract_kimi_stream_json(tool_no_final)

    # Empty final assistant response MUST NOT reuse earlier approval
    empty_final = "\n".join(
        [
            '{"role":"meta","type":"system.version","version":"2.11.1"}',
            '{"role":"assistant","content":"{\\"verdict\\":\\"APPROVE\\"}"}',
            '{"role":"assistant","content":""}',
        ]
    )
    with pytest.raises(RuntimeError, match="non-empty final assistant response"):
        _extract_kimi_stream_json(empty_final)

    # Malformed final event MUST fail closed
    malformed_final = "\n".join(
        [
            '{"role":"meta","type":"system.version","version":"2.11.1"}',
            '{"role":"assistant","content":"{\\"verdict\\":\\"APPROVE\\"}"}',
            '{"role":"assistant", broken',
        ]
    )
    with pytest.raises(RuntimeError, match="Malformed Kimi Code stream-json"):
        _extract_kimi_stream_json(malformed_final)

    # Oversized output (>1 MiB) MUST fail closed
    huge = '{"role":"assistant","content":"' + ("a" * (MAX_CLI_OUTPUT_BYTES + 100)) + '"}'
    with pytest.raises(NativeCLIError, match="safety limit"):
        _extract_kimi_stream_json(huge)


# --- P1-6: Kimi Builder-only & directory/mode snapshot digest ----------------


def test_p1_6_kimi_builder_only_and_snapshot_catches_modes_and_empty_dirs(tmp_path):
    with pytest.raises(ValueError, match="Builder"):
        default_workflow_config(builder="qwen", reviewers=["kimi"], phases=["build"])

    # Kimi IS allowed as Builder with a CLI-enforced reviewer like qwen
    cfg = default_workflow_config(builder="kimi", reviewers=["qwen"], phases=["build"])
    assert normalize_workflow_config(cfg).stages[0].producers == ["kimi"]

    # Snapshot digest detects empty directory creation and file permission changes
    d = tmp_path / "snap"
    d.mkdir()
    f = d / "a.py"
    f.write_text("x = 1\n")
    f.chmod(0o644)
    before = snapshot_directory_digest(d)

    (d / "empty_sub").mkdir()
    after_dir = snapshot_directory_digest(d)
    assert after_dir != before

    (d / "empty_sub").rmdir()
    f.chmod(0o755)
    after_mode = snapshot_directory_digest(d)
    assert after_mode != before


# --- P1-5 & P1-11: Local thinking-model validation & strict loopback transport


def test_p1_5_and_p1_11_local_thinking_model_and_loopback_validation(monkeypatch):
    # Invalid env port rejected strictly
    monkeypatch.setenv("SUPERQODE_MLX_PORT", "70000")
    with pytest.raises(ValueError, match="1 and 65535"):
        local_reviewer.engine_port("mlx")
    monkeypatch.delenv("SUPERQODE_MLX_PORT", raising=False)

    # Unterminated <think> rejected
    with pytest.raises(ValueError, match="unterminated <think>"):
        local_reviewer._clean_reply('<think>{"verdict":"APPROVE","summary":"oops"}')

    # Mocked OpenAI-compatible server returning bad finish_reason, wrong model, None content, redirect, >4MB
    responses: list[tuple[int, dict[str, str], bytes]] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length:
                self.rfile.read(length)
            status, headers, body = responses.pop(0)
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("SUPERQODE_LMSTUDIO_PORT", str(port))
    try:
        # 1. content_filter rejected
        responses.append(
            (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "model": "qwen-test",
                        "choices": [
                            {
                                "finish_reason": "content_filter",
                                "message": {"content": '{"verdict":"APPROVE"}'},
                            }
                        ],
                    }
                ).encode(),
            )
        )
        with pytest.raises(ValueError, match="content_filter"):
            local_reviewer._ask("qwen-test", "hi", 5, engine="lmstudio")

        # 2. Mismatched model identity rejected
        responses.append(
            (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "model": "completely-different-model",
                        "choices": [
                            {
                                "finish_reason": "stop",
                                "message": {"content": '{"verdict":"APPROVE"}'},
                            }
                        ],
                    }
                ).encode(),
            )
        )
        with pytest.raises(ValueError, match="unexpected model"):
            local_reviewer._ask("qwen-test", "hi", 5, engine="lmstudio")

        # 3. Null content with reasoning_content rejected (never becomes "None")
        responses.append(
            (
                200,
                {"Content-Type": "application/json"},
                json.dumps(
                    {
                        "model": "qwen-test",
                        "choices": [
                            {
                                "finish_reason": "stop",
                                "message": {"content": None, "reasoning_content": "thinking..."},
                            }
                        ],
                    }
                ).encode(),
            )
        )
        with pytest.raises(ValueError, match="private reasoning"):
            local_reviewer._ask("qwen-test", "hi", 5, engine="lmstudio")

        # 4. Redirect rejected
        responses.append((302, {"Location": "http://example.com"}, b""))
        with pytest.raises(ValueError, match="redirect"):
            local_reviewer._openai_api("lmstudio", "/v1/chat/completions", {}, timeout=5, port=port)

        # 5. Oversized body (> 4MB) explicitly rejected instead of truncated
        huge_body = (
            b'{"ok":true,"pad":"' + (b"x" * (local_reviewer.MAX_LOCAL_RESPONSE_BYTES + 100)) + b'"}'
        )
        responses.append((200, {"Content-Type": "application/json"}, huge_body))
        with pytest.raises(ValueError, match="safety limit"):
            local_reviewer._openai_api("lmstudio", "/v1/chat/completions", {}, timeout=5, port=port)
    finally:
        server.shutdown()
        server.server_close()


# --- P1-7: Concurrent local qualification & clearing -------------------------


def test_p1_7_concurrent_local_qualification_preserves_peers_and_removals(tmp_path, monkeypatch):
    monkeypatch.setenv("SUPERQODE_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("SUPERQODE_LMSTUDIO_PORT", "12345")

    a_in_flight = threading.Event()
    release_a = threading.Event()

    def fake_installed(model, engine="ollama", **kwargs):
        return local_reviewer._openai_identity(engine, model, 12345)

    def fake_ask(model, prompt, timeout, *, engine="ollama", cancel_event=None):
        if model == "model-a":
            a_in_flight.set()
            release_a.wait(5)
        return json.dumps(
            {
                "verdict": "REQUEST_CHANGES",
                "blocking_issues": [
                    {
                        "severity": "high",
                        "location": "app.py:1",
                        "rationale": "subtracts instead of adds",
                    }
                ],
                "summary": "wrong op",
            }
        )

    monkeypatch.setattr(local_reviewer, "_installed", fake_installed)
    monkeypatch.setattr(local_reviewer, "_ask", fake_ask)

    # Seed existing seat C
    rec_c = local_reviewer.qualify("model-c", engine="lmstudio")

    # Start A in background, complete B, delete C, then let A finish
    err_holder: list[Exception] = []

    def run_a():
        try:
            local_reviewer.qualify("model-a", engine="lmstudio")
        except Exception as exc:
            err_holder.append(exc)

    t = threading.Thread(target=run_a)
    t.start()
    assert a_in_flight.wait(5)

    local_reviewer.qualify("model-b", engine="lmstudio")
    local_reviewer.clear_qualified(rec_c["id"])
    release_a.set()
    t.join(timeout=5)
    assert not err_holder

    models = {r["model"] for r in local_reviewer.qualified_all()}
    assert models == {"model-a", "model-b"}


# --- P1-8: Same loopback endpoint/model rejected across MLX & llama.cpp ------


def test_p1_8_same_local_endpoint_rejected_across_engines_and_duplicate_reviewers(
    tmp_path, monkeypatch
):
    repo = _init_repo(tmp_path / "repo")
    monkeypatch.setenv("SUPERQODE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("SUPERQODE_MLX_PORT", "18080")
    monkeypatch.setenv("SUPERQODE_LLAMACPP_PORT", "18080")

    # Duplicate reviewer rejected BEFORE _member_list deduplication
    with pytest.raises(ValueError, match="more than once"):
        default_workflow_config(builder="codex", reviewers=["grok", "grok"], phases=["plan"])

    # Register MLX writer and llama.cpp reviewer pointing at identical 127.0.0.1:18080/shared-model
    w_digest = local_reviewer._openai_identity("mlx", "shared-model", 18080)
    r_digest = local_reviewer._openai_identity("llama.cpp", "shared-model", 18080)
    w_rec = {
        "engine": "mlx",
        "model": "shared-model",
        "digest": w_digest,
        "port": 18080,
        "id": "local-write-" + w_digest[:16],
        "checked": time.time(),
        "passed": 2,
    }
    r_rec = {
        "engine": "llama.cpp",
        "model": "shared-model",
        "digest": r_digest,
        "port": 18080,
        "id": "local-" + r_digest[:16],
        "checked": time.time(),
    }
    local_writer._save_registry([w_rec])
    local_reviewer._save_registry([r_rec])
    monkeypatch.setattr(
        local_reviewer,
        "_installed",
        lambda model, engine="ollama", **kw: local_reviewer._openai_identity(engine, model, 18080),
    )

    cfg = default_workflow_config(
        builder=w_rec["id"],
        reviewers=[r_rec["id"]],
        phases=["build"],
    )
    pre = workflow_preflight(repo, cfg, state_root=tmp_path / "state")
    assert any("same local model endpoint" in b for b in pre["blockers"])


# --- P1-10: Early cancel, bounded descendant cleanup, interruptible local HTTP


def test_p1_10_early_cancel_descendant_cleanup_and_local_http_cancel(tmp_path, monkeypatch):
    # 1. Descendant cleanup finishes promptly (no hang on grandchild holding stdout)
    t0 = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        _run_cli_process(
            [
                sys.executable,
                "-c",
                "import subprocess, time; subprocess.Popen(['sleep', '30']); time.sleep(30)",
            ],
            cwd=tmp_path,
            env=dict(os.environ),
            timeout_s=1,
            cancel_event=None,
            label="descendant-test",
        )
    assert time.monotonic() - t0 < 2.2

    # 2. Local HTTP request interrupts promptly on cancel_event
    started = threading.Event()
    release = threading.Event()

    class SlowHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            started.set()
            release.wait(10)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"{}")

        def log_message(self, *args):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), SlowHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    cancel = threading.Event()
    try:
        t1 = time.monotonic()

        def trigger():
            started.wait(2)
            time.sleep(0.1)
            cancel.set()

        threading.Thread(target=trigger, daemon=True).start()
        with pytest.raises(InvocationCancelled):
            local_reviewer._openai_api(
                "lmstudio",
                "/v1/chat/completions",
                {"model": "m"},
                timeout=15,
                port=port,
                cancel_event=cancel,
            )
        assert time.monotonic() - t1 < 2.0
    finally:
        release.set()
        srv.shutdown()
        srv.server_close()

    # 3. Early cancel during preflight succeeds cleanly instead of "Workflow not found"
    repo = _init_repo(tmp_path / "repo")
    svc = DesktopService(root=tmp_path / "desktop")
    try:
        proj = svc.open_project(str(repo))["id"]
        in_preflight = threading.Event()
        resume_preflight = threading.Event()
        import superqode.quorum.workflow as wf

        real_preflight = wf.workflow_preflight

        def slow_preflight(*args, **kwargs):
            in_preflight.set()
            resume_preflight.wait(5)
            return real_preflight(*args, **kwargs)

        monkeypatch.setattr(wf, "workflow_preflight", slow_preflight)
        calls = 0

        def counting_invoker(*args, **kwargs):
            nonlocal calls
            calls += 1
            return json.dumps({"verdict": "APPROVE", "summary": "ok"})

        run_err: list[Exception] = []

        def run_bg():
            try:
                svc.quorum.workflow_run(
                    {
                        "project": proj,
                        "run_id": "wfr-early-cancel",
                        "task": "Test early cancel",
                        "builder": "codex",
                        "reviewers": ["grok"],
                        "phases": ["plan"],
                    },
                    invoker=counting_invoker,
                    writer_invoker=counting_invoker,
                )
            except Exception as exc:
                run_err.append(exc)

        th = threading.Thread(target=run_bg)
        th.start()
        assert in_preflight.wait(5)
        cancel_res = svc.dispatch(
            "quorum.workflow.cancel", {"project": proj, "run_id": "wfr-early-cancel"}
        )
        assert cancel_res["cancelled"] is True
        resume_preflight.set()
        th.join(timeout=5)
        assert calls == 0
    finally:
        svc.close()


# --- P2-14: Single-reviewer contradictory BLOCKER/PENDING criteria rejected --


def test_p2_14_single_reviewer_contradictory_criteria_holds(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    state = tmp_path / "state"

    for bad_label in ("BLOCKER", "PENDING"):
        spec = QuorumSpec(members=["grok"], policy="severity-gated", max_review_rounds=1)
        res = run_quorum_review(
            repo,
            spec,
            diff_text="+x = 1",
            state_root=state / bad_label,
            invoker=lambda m, p, c, t, lbl=bad_label: json.dumps(
                {
                    "verdict": "APPROVE",
                    "criteria": {"correctness": lbl, "scope_security": "MET"},
                    "summary": "approved despite blocker/pending",
                }
            ),
        )
        assert res.decision is not None
        assert res.decision.consensus_reached is False
        assert res.decision.verdict == "HOLD"

    cfg = default_workflow_config(
        builder="codex", reviewers=["grok"], phases=["build"], max_rounds=1
    )
    wf_res = run_workflow(
        repo,
        cfg,
        "Fix add",
        state_root=state / "wf",
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            "fixed",
        )[1],
        invoker=lambda m, p, c, t: json.dumps(
            {
                "verdict": "APPROVE",
                "criteria": {"correctness": "BLOCKER", "verification": "PENDING"},
                "summary": "looks fine",
            }
        ),
    )
    assert wf_res["status"] == "paused"
    assert wf_res["can_apply"] is False


# --- P2-15: Oversized workflow payload compacted safely below 16 MiB ---------


def test_p2_15_oversized_rpc_payload_is_compacted(tmp_path):
    svc = DesktopService(root=tmp_path / "desktop")
    try:
        giant = "x" * 5_000_000
        payload = {
            "run_id": "wfr-huge",
            "status": "completed",
            "collaboration_events": [
                {"action": "proposal", "member": "codex", "response": giant},
                {"action": "response", "member": "grok", "response": giant},
            ],
            "events": [
                {"action": "proposal", "member": "codex", "response": giant},
            ],
        }
        compacted = svc.quorum._compact_workflow_rpc(payload)
        assert compacted.get("rpc_truncated") is True
        raw_bytes = len(json.dumps(compacted).encode("utf-8"))
        assert raw_bytes < 8 * 1024 * 1024
    finally:
        svc.close()


# --- P2-17: SuperagentOS desktop preview never starts stopped VM -------------


from saos_control import control  # noqa: F401, E402


def test_p2_17_superagentos_preview_does_not_start_stopped_vm(control, tmp_path):
    repo = _init_repo(tmp_path / "project")
    control.machine.update(power="stopped")
    svc = DesktopService(root=tmp_path / "desktop")
    try:
        proj = svc.open_project(str(repo))["id"]
        preview = svc.dispatch(
            "quorum.workflow.preview",
            {
                "project": proj,
                "execution_target": "superagentos",
                "superagentos": {"machine": "dev", "auto_start": True},
                "builder": "codex",
                "reviewers": ["grok"],
                "phases": ["plan"],
            },
        )
        assert preview["superagentos"]["power"] == "stopped"
        assert preview["superagentos"].get("will_auto_start") is True
        assert not any(req.get("op") == "start" for req in control.requests)
    finally:
        svc.close()
