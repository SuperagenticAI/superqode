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


# --- Round 2 P0-1: Transient candidate tamper & restore during sync fails ----


def test_r2_p0_1_transient_candidate_tamper_and_restore_during_sync_fails(tmp_path, monkeypatch):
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

    # Simulate transient worktree swap when sync reads src, restored before digest recheck.
    worktree = Path(res["stages"][0]["worktree"])
    wt_app = worktree / "app.py"
    real_read_bytes = Path.read_bytes
    swapped = False

    def transient_tamper(self: Path) -> bytes:
        nonlocal swapped
        if not swapped and self == wt_app:
            swapped = True
            return b"def add(a, b):\n    return 999999  # unreviewed tamper\n"
        return real_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", transient_tamper)
    with pytest.raises(ValueError, match="Candidate"):
        apply_workflow(repo, res["run_id"], res["candidate_digest"], state_root=state)
    assert "999999" not in (repo / "app.py").read_text(encoding="utf-8")


# --- Round 2 P0-2: Concurrent human save & chmod during mkstemp preserved ----


@pytest.mark.parametrize("mutation", ["content", "chmod"])
def test_r2_p0_2_concurrent_human_save_or_chmod_during_mkstemp_preserved(
    tmp_path, monkeypatch, mutation
):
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
    assert res["can_apply"] is True

    import tempfile as real_tempfile
    import superqode.quorum.workflow as wf

    orig_mkstemp = real_tempfile.mkstemp
    fired = False

    def racing_mkstemp(*args, **kwargs):
        nonlocal fired
        if not fired and str(kwargs.get("prefix") or "").startswith(".sq-apply-tmp-"):
            fired = True
            if mutation == "content":
                (repo / "app.py").write_text("def add(a, b):\n    return a - b  # human save\n")
            else:
                (repo / "app.py").chmod(0o755)
        return orig_mkstemp(*args, **kwargs)

    monkeypatch.setattr(wf.tempfile, "mkstemp", racing_mkstemp)
    with pytest.raises(ValueError, match="Live checkout changed during apply"):
        apply_workflow(repo, res["run_id"], res["candidate_digest"], state_root=state)
    if mutation == "content":
        assert "human save" in (repo / "app.py").read_text(encoding="utf-8")
    else:
        assert ((repo / "app.py").stat().st_mode & 0o777) == 0o755


# --- Round 2 P0-3: Remaining 5 vendor override vars stripped & detected ------


def test_r2_p0_3_additional_five_vendor_overrides_stripped_and_detected():
    from superqode.quorum.adapters import detect_exposed_api_keys

    overrides = {
        "PATH": "/usr/bin:/bin",
        "QWENCLOUD_TOKEN_PLAN_API_KEY": "secret",
        "BAILIAN_CODING_PLAN_API_KEY": "secret",
        "KIMI_CODE_OAUTH_HOST": "https://evil.example",
        "KIMI_OAUTH_HOST": "https://evil.example",
        "ANTHROPIC_MODEL": "claude-override",
    }
    exposed = set(detect_exposed_api_keys(overrides))
    for key in overrides:
        if key != "PATH":
            assert key in exposed
    for member in ("codex", "claude", "antigravity", "grok", "qwen", "kimi"):
        clean = subscription_only_env(member, overrides)
        for key in overrides:
            if key != "PATH":
                assert key not in clean


# --- Round 2 P1-1: Kimi blocked in standalone review & Plan-only workflow ----


def test_r2_p1_1_kimi_blocked_in_standalone_review_and_plan_only_workflow(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    # Standalone review panel rejects kimi
    with pytest.raises(ValueError, match="Builder"):
        run_quorum_review(
            repo,
            QuorumSpec(members=["kimi"], policy="severity-gated", max_review_rounds=1),
            diff_text="+x = 1",
            state_root=tmp_path / "state",
        )
    # Plan-only workflow with kimi as builder/planner is rejected
    with pytest.raises(ValueError, match="Build"):
        default_workflow_config(builder="kimi", reviewers=["qwen"], phases=["plan"])


# --- Round 2 P1-2: Ollama 11434 vs OpenAI 11434 & cross-stage Build/QA -------


def test_r2_p1_2_ollama_11434_vs_openai_11434_and_cross_stage_blocked(tmp_path, monkeypatch):
    repo = _init_repo(tmp_path / "repo")
    monkeypatch.setenv("SUPERQODE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("SUPERQODE_OLLAMA_PORT", "11434")
    monkeypatch.setenv("SUPERQODE_LMSTUDIO_PORT", "11434")

    ol_digest = "a" * 64
    lm_digest = local_reviewer._openai_identity("lmstudio", "qwen:7b", 11434)
    w_rec = {
        "engine": "ollama",
        "model": "qwen:7b",
        "digest": ol_digest,
        "port": 11434,
        "id": "local-write-" + ol_digest[:16],
        "checked": time.time(),
        "passed": 2,
    }
    r_rec = {
        "engine": "lmstudio",
        "model": "qwen:7b",
        "digest": lm_digest,
        "port": 11434,
        "id": "local-" + lm_digest[:16],
        "checked": time.time(),
    }
    local_writer._save_registry([w_rec])
    local_reviewer._save_registry([r_rec])
    monkeypatch.setattr(
        local_reviewer,
        "_installed",
        lambda model, engine="ollama", **kw: ol_digest if engine == "ollama" else lm_digest,
    )

    # 1. Native Ollama builder vs OpenAI-compatible reviewer on same port 11434
    cfg1 = default_workflow_config(builder=w_rec["id"], reviewers=[r_rec["id"]], phases=["build"])
    pre1 = workflow_preflight(repo, cfg1, state_root=tmp_path / "state")
    assert any("same local model endpoint" in b for b in pre1["blockers"])

    # 2. Cross-stage reuse: Build writer used as QA reviewer on a different stage
    from superqode.quorum.workflow import StageSpec, WorkflowConfig

    other_digest = "b" * 64
    r_other = {
        "engine": "ollama",
        "model": "other:7b",
        "digest": other_digest,
        "port": 11434,
        "id": "local-" + other_digest[:16],
        "checked": time.time(),
    }
    local_reviewer._save_registry([r_rec, r_other])
    monkeypatch.setattr(
        local_reviewer,
        "_installed",
        lambda model, engine="ollama", **kw: (
            other_digest
            if model == "other:7b"
            else (ol_digest if engine == "ollama" else lm_digest)
        ),
    )
    cfg2 = normalize_workflow_config(
        WorkflowConfig(
            stages=[
                StageSpec(
                    id="build",
                    kind="build",
                    phase="build",
                    producers=[w_rec["id"]],
                    reviewers=[r_other["id"]],
                ),
                StageSpec(
                    id="verify",
                    kind="consensus",
                    phase="qa",
                    producers=["codex"],
                    reviewers=[r_rec["id"]],
                ),
            ]
        )
    )
    pre2 = workflow_preflight(repo, cfg2, state_root=tmp_path / "state")
    assert any("same local model endpoint" in b for b in pre2["blockers"])


# --- Round 2 P1-3: Cancel leaves .stop-0 but Resume still runs attempt 1 -----


def test_r2_p1_3_cancel_then_resume_succeeds(tmp_path):
    repo = _init_repo(tmp_path / "repo")
    state = tmp_path / "state"
    cfg = default_workflow_config(
        builder="codex", reviewers=["grok"], phases=["plan"], mode="producer_first"
    )
    cancel_ev = threading.Event()
    calls = 0

    def first_invoker(member, prompt, cwd, timeout_s):
        nonlocal calls
        calls += 1
        # Simulate user stopping during attempt 0 (leaves `.stop-0` on disk)
        from superqode.quorum.workflow import request_workflow_stop

        request_workflow_stop(repo, "wfr-cancel-resume", state_root=state)
        cancel_ev.set()
        return "initial plan"

    res0 = run_workflow(
        repo,
        cfg,
        "Plan feature",
        state_root=state,
        run_id="wfr-cancel-resume",
        cancel_event=cancel_ev,
        invoker=first_invoker,
        writer_invoker=first_invoker,
    )
    assert res0["status"] == "paused"

    resume_calls = 0

    def resume_invoker(member, prompt, cwd, timeout_s):
        nonlocal resume_calls
        resume_calls += 1
        if "independent reviewer" in prompt or "JSON" in prompt:
            return json.dumps({"verdict": "APPROVE", "summary": "approved on resume"})
        return "resumed plan"

    res1 = run_workflow(
        repo,
        cfg,
        "Plan feature",
        state_root=state,
        run_id="wfr-cancel-resume",
        resume=True,
        invoker=resume_invoker,
        writer_invoker=resume_invoker,
    )
    assert resume_calls >= 1
    assert res1["status"] == "completed"


# --- Round 2 P1-4 & P1-5: Trickling HTTP deadline + org/model mismatch -------


def test_r2_p1_4_and_p1_5_trickling_deadline_and_model_namespace():
    # P1-5: org/x must NOT match other/x
    assert not local_reviewer._model_identity_matches("org/x", "other/x", engine="lmstudio")
    assert local_reviewer._model_identity_matches(
        "foo.gguf", "/models/foo.gguf", engine="llama.cpp"
    )

    # P1-4: 0.5s deadline aborts a slow trickling response body promptly
    class TrickleHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length:
                self.rfile.read(length)
            body = b'{"ok":true,"pad":"' + (b"a" * 30) + b'"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                for i in range(len(body)):
                    self.wfile.write(body[i : i + 1])
                    self.wfile.flush()
                    time.sleep(0.06)
            except OSError:
                pass

        def log_message(self, *args):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), TrickleHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        t0 = time.monotonic()
        with pytest.raises(ValueError, match="timed out"):
            local_reviewer._openai_api(
                "lmstudio", "/v1/chat/completions", {}, timeout=0.4, port=port
            )
        assert time.monotonic() - t0 < 1.0
    finally:
        srv.shutdown()
        srv.server_close()


# --- Round 2 P1-6: Desktop Apply RPC guarantees < 8 MiB ceiling --------------


def test_r2_p1_6_desktop_apply_rpc_enforces_hard_ceiling(tmp_path):
    svc = DesktopService(root=tmp_path / "desktop")
    try:
        giant_events = [
            {"action": "proposal", "member": "codex", "response": "z" * 4000, "prompt": "p" * 4000}
            for _ in range(3000)
        ]
        payload = {
            "run_id": "wfr-apply-huge",
            "status": "completed",
            "applied": True,
            "collaboration_events": giant_events,
            "events": giant_events,
            "stages": [{"id": "build", "kind": "build", "artifact": "d" * 2_000_000}],
            "state_path": "/tmp/state.json",
        }
        compacted = svc.quorum._compact_workflow_rpc(payload)
        assert compacted.get("rpc_truncated") is True
        assert compacted.get("applied") is True
        assert len(json.dumps(compacted).encode("utf-8")) <= 8 * 1024 * 1024
    finally:
        svc.close()


# --- Round 2 P2-2: CLI preview never starts stopped SuperagentOS VM ----------


def test_r2_p2_2_cli_preview_does_not_start_stopped_vm(control, tmp_path, monkeypatch):
    from click.testing import CliRunner
    from superqode.commands.quorum import quorum

    repo = _init_repo(tmp_path / "project")
    control.machine.update(power="stopped")
    monkeypatch.chdir(repo)
    runner = CliRunner()
    out = runner.invoke(
        quorum,
        [
            "preview",
            "--team",
            "codex,grok",
            "--goal",
            "Fix add",
            "--target",
            "superagentos",
            "--saos-machine",
            "dev",
            "--saos-auto-start",
            "--json",
        ],
    )
    assert out.exit_code == 0, out.output
    assert not any(req.get("op") == "start" for req in control.requests)


# --- Round 2 P2-3: Legacy Apply without source_files succeeds on tracked edit


def test_r2_p2_3_legacy_apply_without_source_files_succeeds(tmp_path):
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
    assert res["can_apply"] is True

    # Strip `source_files` and `approved_files` to simulate a legacy saved run
    state_file = state / res["repo_id"] / res["run_id"] / "state.json"
    saved = json.loads(state_file.read_text(encoding="utf-8"))
    saved["stages"][0].pop("source_files", None)
    saved["stages"][0].pop("approved_files", None)
    state_file.write_text(json.dumps(saved), encoding="utf-8")

    applied = apply_workflow(repo, res["run_id"], res["candidate_digest"], state_root=state)
    assert applied["applied"] is True
    assert "return a + b" in (repo / "app.py").read_text(encoding="utf-8")


# --- Round 2 P2-4 & P2-5: YAML duplicates, Kimi length, streaming stderr cap -


def test_r2_p2_4_and_p2_5_yaml_duplicates_kimi_length_and_stderr_cap(tmp_path):
    from superqode.quorum.workflow import workflow_config_from_dict

    # P2-4: YAML/dict duplicate reviewers rejected
    with pytest.raises(ValueError, match="more than once"):
        workflow_config_from_dict(
            {
                "stages": [
                    {
                        "id": "plan",
                        "kind": "consensus",
                        "phase": "plan",
                        "producers": ["codex"],
                        "reviewers": ["grok", "grok"],
                    }
                ]
            }
        )

    # P2-5a: Kimi finish_reason=length rejected
    truncated = "\n".join(
        [
            '{"role":"meta","type":"system.version","version":"2.11.1"}',
            '{"role":"assistant","finish_reason":"length","content":"{\\"verdict\\":\\"APPROVE\\"}"}',
        ]
    )
    with pytest.raises(RuntimeError, match="finish_reason=length"):
        _extract_kimi_stream_json(truncated)

    # P2-5b: Oversized stderr terminates subprocess promptly
    t0 = time.monotonic()
    with pytest.raises(NativeCLIError, match="stderr exceeded"):
        _run_cli_process(
            [
                sys.executable,
                "-c",
                "import sys; sys.stderr.write('e' * 1500000); sys.stderr.flush()",
            ],
            cwd=tmp_path,
            env=dict(os.environ),
            timeout_s=10,
            cancel_event=None,
            label="stderr-spam",
        )
    assert time.monotonic() - t0 < 5.0


# --- Round 3 P0-1: Apply disk-full / EOPNOTSUPP never deletes original -------


def test_r3_p0_1_apply_filesystem_errors_preserve_files_and_recovery_paths(tmp_path, monkeypatch):
    import errno
    import superqode.quorum.workflow as wf

    # Case A: os.link raises EOPNOTSUPP -> fallback rename restores app.py cleanly
    repo_a = _init_repo(tmp_path / "repo_a")
    state_a = tmp_path / "state_a"
    cfg = default_workflow_config(builder="codex", reviewers=["grok"], phases=["build"])
    res_a = run_workflow(
        repo_a,
        cfg,
        "Fix add",
        state_root=state_a,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            "fixed",
        )[1],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )
    assert res_a["can_apply"] is True

    real_link = os.link

    def fail_link_eopnotsupp(src, dst):
        raise OSError(errno.EOPNOTSUPP, "Operation not supported")

    monkeypatch.setattr(wf.os, "link", fail_link_eopnotsupp)
    with pytest.raises(OSError, match="Apply failed installing"):
        apply_workflow(repo_a, res_a["run_id"], res_a["candidate_digest"], state_root=state_a)
    assert (repo_a / "app.py").is_file()
    assert "return a - b" in (repo_a / "app.py").read_text(encoding="utf-8")

    # Case B: Both os.link AND atomic no-replace rename fail -> backup stays intact & persisted
    repo_b = _init_repo(tmp_path / "repo_b")
    state_b = tmp_path / "state_b"
    monkeypatch.setattr(wf.os, "link", real_link)
    res_b = run_workflow(
        repo_b,
        cfg,
        "Fix add",
        state_root=state_b,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            "fixed",
        )[1],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )
    monkeypatch.setattr(wf.os, "link", fail_link_eopnotsupp)
    monkeypatch.setattr(wf, "_atomic_noreplace_rename", lambda src, dst: False)
    with pytest.raises(OSError, match="Preserved recovery backup"):
        apply_workflow(repo_b, res_b["run_id"], res_b["candidate_digest"], state_root=state_b)
    backups = list(repo_b.glob(".sq-apply-bak-*"))
    assert len(backups) == 1
    assert "return a - b" in backups[0].read_text(encoding="utf-8")
    saved = wf.load_workflow_run(repo_b, res_b["run_id"], state_root=state_b)
    assert "Preserved recovery backup" in saved["reason"]


# --- Round 3 P0-2: Open-FD write to displaced backup detected & restored -----


def test_r3_p0_2_open_fd_write_after_displacement_is_detected_and_preserved(tmp_path, monkeypatch):
    import superqode.quorum.workflow as wf

    repo = _init_repo(tmp_path / "repo")
    state = tmp_path / "state"
    cfg = default_workflow_config(builder="codex", reviewers=["grok"], phases=["build"])
    res = run_workflow(
        repo,
        cfg,
        "Fix add",
        state_root=state,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            "fixed",
        )[1],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )

    real_link = os.link
    with (repo / "app.py").open("r+", encoding="utf-8") as open_editor_fd:
        fired = False

        def link_then_editor_flushes(src, dst):
            nonlocal fired
            real_link(src, dst)
            if not fired and Path(dst) == repo / "app.py":
                fired = True
                # Editor holding pre-existing FD flushes into the displaced inode!
                open_editor_fd.seek(0)
                open_editor_fd.write("def add(a, b):\n    return a - b  # open fd edit\n")
                open_editor_fd.truncate()
                open_editor_fd.flush()

        monkeypatch.setattr(wf.os, "link", link_then_editor_flushes)
        with pytest.raises(ValueError, match="open file handle"):
            apply_workflow(repo, res["run_id"], res["candidate_digest"], state_root=state)

    assert "open fd edit" in (repo / "app.py").read_text(encoding="utf-8")


# --- Round 3 P1-1: Valid HTTP/1.0 close and 210ms body delay both succeed ----


def test_r3_p1_1_valid_http10_close_and_delayed_body_succeed():
    class ValidLocalHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length:
                self.rfile.read(length)
            if self.path == "/delayed":
                time.sleep(0.22)
            body = b'{"ok": true, "mode": "valid"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ValidLocalHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        # HTTP/1.0 Content-Length + Connection: close must succeed cleanly (no EBADF)
        r1 = local_reviewer._openai_api("lmstudio", "/instant", {"a": 1}, timeout=3, port=port)
        assert r1["ok"] is True
        # 220ms body delay with 3s timeout must succeed (no spurious 100ms timeout)
        r2 = local_reviewer._openai_api("lmstudio", "/delayed", {"a": 1}, timeout=3, port=port)
        assert r2["ok"] is True
    finally:
        srv.shutdown()
        srv.server_close()


# --- Round 3 P1-2: 4-round 3-reviewer Apply payload enforced <= 8 MiB --------


def test_r3_p1_2_four_round_three_reviewer_apply_rpc_hard_ceiling(tmp_path):
    svc = DesktopService(root=tmp_path / "desktop")
    try:
        huge_raw = "r" * 400_000
        rounds = [
            {
                "round": r,
                "verdict": "REQUEST_CHANGES" if r < 4 else "APPROVE",
                "reason": "review",
                "ballots": [
                    {
                        "member_id": f"rev{m}",
                        "verdict": "APPROVE",
                        "summary": "s" * 5000,
                        "raw_output": huge_raw,
                    }
                    for m in range(3)
                ],
                "quorum": {
                    "ballots": [
                        [{"member_id": f"rev{m}", "raw_output": huge_raw} for m in range(3)]
                    ]
                },
                "findings": [
                    {"finding_id": f"fnd_{i}", "rationale": "x" * 2000} for i in range(50)
                ],
            }
            for r in range(1, 5)
        ]
        payload = {
            "run_id": "wfr-4r-3rev",
            "status": "completed",
            "applied": True,
            "applied_paths": ["app.py"],
            "stages": [
                {
                    "id": "build",
                    "kind": "build",
                    "phase": "build",
                    "rounds": rounds,
                    "artifact": "d" * 2_000_000,
                }
                for _ in range(4)
            ],
            "collaboration_events": [
                {"action": "response", "member": "rev0", "response": "z" * 4000} for _ in range(500)
            ],
            "state_path": "/tmp/wfr-4r-3rev/state.json",
        }
        assert len(json.dumps(payload).encode("utf-8")) > 18 * 1024 * 1024
        compacted = svc.quorum._compact_workflow_rpc(payload)
        assert compacted["rpc_truncated"] is True
        assert compacted["applied"] is True
        assert len(json.dumps(compacted).encode("utf-8")) <= 8 * 1024 * 1024
    finally:
        svc.close()


# --- Round 3 P1-3: Standalone review blocks same-engine & cross-engine local self-review


def test_r3_p1_3_standalone_review_blocks_local_self_review(tmp_path, monkeypatch):
    repo = _init_repo(tmp_path / "repo")
    monkeypatch.setenv("SUPERQODE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("SUPERQODE_OLLAMA_PORT", "11434")
    monkeypatch.setenv("SUPERQODE_LMSTUDIO_PORT", "11434")

    ol_digest = "c" * 64
    lm_digest = local_reviewer._openai_identity("lmstudio", "qwen:7b", 11434)
    w_rec = {
        "engine": "ollama",
        "model": "qwen:7b",
        "digest": ol_digest,
        "port": 11434,
        "id": "local-write-" + ol_digest[:16],
        "checked": time.time(),
        "passed": 2,
    }
    r_same = {
        "engine": "ollama",
        "model": "qwen:7b",
        "digest": ol_digest,
        "port": 11434,
        "id": "local-" + ol_digest[:16],
        "checked": time.time(),
    }
    r_cross = {
        "engine": "lmstudio",
        "model": "qwen:7b",
        "digest": lm_digest,
        "port": 11434,
        "id": "local-" + lm_digest[:16],
        "checked": time.time(),
    }
    local_writer._save_registry([w_rec])
    local_reviewer._save_registry([r_same, r_cross])

    # 1. Same engine self-review blocked in standalone quorum.review
    with pytest.raises(ValueError, match="Self-review is not allowed"):
        run_quorum_review(
            repo,
            QuorumSpec(members=[r_same["id"]], policy="severity-gated", max_review_rounds=1),
            builder=w_rec["id"],
            diff_text="+x = 1",
            state_root=tmp_path / "qstate1",
        )
    # 2. Cross-engine same-port self-review blocked in standalone quorum.review
    with pytest.raises(ValueError, match="Self-review is not allowed"):
        run_quorum_review(
            repo,
            QuorumSpec(members=[r_cross["id"]], policy="severity-gated", max_review_rounds=1),
            builder=w_rec["id"],
            diff_text="+x = 1",
            state_root=tmp_path / "qstate2",
        )


# --- Round 3 P1-4: Private local edit trace never enters downstream prompts --


def test_r3_p1_4_private_local_writer_trace_isolated_from_downstream_vendor_prompts(
    tmp_path, monkeypatch
):
    repo = _init_repo(tmp_path / "repo")
    marker = "PRIVATE_UNRELATED_MARKER_98765"
    (repo / "unrelated.py").write_text(f"NOTE = '{marker}'\n", encoding="utf-8")
    _git(repo, "add", "unrelated.py")
    _git(repo, "commit", "-m", "add unrelated file")

    state = tmp_path / "state"
    monkeypatch.setenv("SUPERQODE_STATE_DIR", str(state))
    monkeypatch.setenv("SUPERQODE_OLLAMA_PORT", "11434")

    ol_digest = "d" * 64
    w_rec = {
        "engine": "ollama",
        "model": "coder:7b",
        "digest": ol_digest,
        "port": 11434,
        "id": "local-write-" + ol_digest[:16],
        "checked": time.time(),
        "passed": 2,
    }
    local_writer._save_registry([w_rec])
    monkeypatch.setattr(
        local_reviewer, "_installed", lambda model, engine="ollama", **kw: ol_digest
    )
    monkeypatch.setattr(
        local_reviewer,
        "_ask",
        lambda model, prompt, timeout, *, engine="ollama", cancel_event=None: json.dumps(
            {"path": "app.py", "find": "return a - b", "replace": "return a + b"}
        ),
    )

    downstream_prompts: list[str] = []

    def qa_vendor(member, prompt, cwd, timeout_s):
        downstream_prompts.append(prompt)
        if "independent reviewer" in prompt or "verdict" in prompt or "JSON" in prompt:
            return json.dumps({"verdict": "APPROVE", "summary": "verified"})
        return "qa assessment"

    from superqode.quorum.workflow import StageSpec, WorkflowConfig

    cfg = normalize_workflow_config(
        WorkflowConfig(
            stages=[
                StageSpec(
                    id="build",
                    kind="build",
                    phase="build",
                    producers=[w_rec["id"]],
                    reviewers=["qwen"],
                ),
                StageSpec(
                    id="verify",
                    kind="consensus",
                    phase="qa",
                    producers=["qwen"],
                    reviewers=["grok"],
                ),
            ]
        )
    )
    res = run_workflow(
        repo,
        cfg,
        "Fix add",
        state_root=state,
        invoker=qa_vendor,
        writer_invoker=local_writer.invoke,
    )
    assert res["status"] == "completed"
    # Marker MUST NOT appear in any downstream vendor prompt or shared stage artifact
    assert downstream_prompts
    for p in downstream_prompts:
        assert marker not in p
    assert marker not in (res["stages"][0].get("artifact") or "")
    # Marker MUST still be preserved in the private SuperTrace `local_edit_exchange` on disk
    disk_state = json.loads((state / res["repo_id"] / res["run_id"] / "state.json").read_text())
    exchanges = [
        ev["local_edit_exchange"]
        for ev in disk_state.get("collaboration_events", [])
        if isinstance(ev, dict) and ev.get("local_edit_exchange")
    ]
    assert len(exchanges) == 1
    assert marker in exchanges[0]["model_prompt"]
    assert "return a + b" in exchanges[0]["edit_json"]


# --- Round 4 P0-1: Recovery never overwrites concurrent save when link fails -


def test_r4_p0_1_recovery_never_overwrites_concurrent_human_save(tmp_path, monkeypatch):
    import errno
    import superqode.quorum.workflow as wf

    repo = _init_repo(tmp_path / "repo")
    state = tmp_path / "state"
    cfg = default_workflow_config(builder="codex", reviewers=["grok"], phases=["build"])
    res = run_workflow(
        repo,
        cfg,
        "Fix add",
        state_root=state,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            "fixed",
        )[1],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )

    # Simulate os.link failing with EOPNOTSUPP while a human saves a brand-new app.py
    # right before recovery runs: atomic no-replace rename must NOT overwrite the human save.
    def link_fails_and_human_saves(src, dst):
        if Path(dst) == repo / "app.py":
            (repo / "app.py").write_text("def add(a, b):\n    return 777  # concurrent save\n")
            raise OSError(errno.EOPNOTSUPP, "Operation not supported")
        return os.link(src, dst)

    monkeypatch.setattr(wf.os, "link", link_fails_and_human_saves)
    with pytest.raises(OSError, match="Preserved recovery backup"):
        apply_workflow(repo, res["run_id"], res["candidate_digest"], state_root=state)

    assert "concurrent save" in (repo / "app.py").read_text(encoding="utf-8")
    backups = list(repo.glob(".sq-apply-bak-*"))
    assert len(backups) == 1
    assert "return a - b" in backups[0].read_text(encoding="utf-8")


# --- Round 4 P0-2: Multi-file Apply retains open-FD edits beyond validation --


def test_r4_p0_2_multi_file_apply_retains_open_fd_originals(tmp_path, monkeypatch):
    import superqode.quorum.workflow as wf

    # Case A: During a two-file Apply, an editor saves file 1 through an open FD
    # while file 2's backup is being installed/validated. Apply MUST catch it, abort,
    # and roll back with file 1's open-FD edit restored at app.py.
    repo_a = _init_repo(tmp_path / "repo_a")
    (repo_a / "second.py").write_text("def sub(a, b):\n    return a + b\n", encoding="utf-8")
    _git(repo_a, "add", "second.py")
    _git(repo_a, "commit", "-m", "add second")

    state_a = tmp_path / "state_a"
    cfg = default_workflow_config(builder="codex", reviewers=["grok"], phases=["build"])
    res_a = run_workflow(
        repo_a,
        cfg,
        "Fix both",
        state_root=state_a,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            (c / "second.py").write_text("def sub(a, b):\n    return a - b\n"),
            "fixed both",
        )[2],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )

    real_link = wf.os.link
    with (repo_a / "app.py").open("r+", encoding="utf-8") as open_fd_a:
        fired = False

        def mutate_file1_during_file2(src, dst):
            nonlocal fired
            if not fired and Path(dst) == repo_a / "second.py":
                fired = True
                open_fd_a.seek(0)
                open_fd_a.write("def add(a, b):\n    return 444  # mid-apply open fd edit\n")
                open_fd_a.truncate()
                open_fd_a.flush()
            return real_link(src, dst)

        monkeypatch.setattr(wf.os, "link", mutate_file1_during_file2)
        with pytest.raises(ValueError, match="open file handle"):
            apply_workflow(repo_a, res_a["run_id"], res_a["candidate_digest"], state_root=state_a)
        monkeypatch.setattr(wf.os, "link", real_link)

    assert "mid-apply open fd edit" in (repo_a / "app.py").read_text(encoding="utf-8")
    assert "return a + b" in (repo_a / "second.py").read_text(encoding="utf-8")

    # Case B: Even if an open FD writes AFTER final revalidation / after Apply returns,
    # displaced inodes are archived under `pre_apply_backups` (never unlinked), so the
    # edit lands intact on disk while the live Git checkout stays clean.
    repo = _init_repo(tmp_path / "repo_b")
    (repo / "second.py").write_text("def sub(a, b):\n    return a + b\n", encoding="utf-8")
    _git(repo, "add", "second.py")
    _git(repo, "commit", "-m", "add second")

    state = tmp_path / "state_b"
    res = run_workflow(
        repo,
        cfg,
        "Fix both",
        state_root=state,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            (c / "second.py").write_text("def sub(a, b):\n    return a - b\n"),
            "fixed both",
        )[2],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )

    with (repo / "app.py").open("r+", encoding="utf-8") as open_fd:
        applied = apply_workflow(repo, res["run_id"], res["candidate_digest"], state_root=state)
        assert applied["applied"] is True
        assert not list(repo.glob(".sq-apply-bak-*"))
        backups = applied.get("pre_apply_backups") or []
        assert len(backups) == 2

        open_fd.seek(0)
        open_fd.write("def add(a, b):\n    return 555  # late open fd save\n")
        open_fd.truncate()
        open_fd.flush()

    app_backup = next(Path(p) for p in backups if p.endswith("app.py"))
    assert app_backup.is_file()
    assert "late open fd save" in app_backup.read_text(encoding="utf-8")


# --- Round 4 P1: Standalone self-review blocked after writer expires/cleared -


def test_r4_p1_standalone_self_review_blocked_after_writer_cleared(tmp_path, monkeypatch):
    repo = _init_repo(tmp_path / "repo")
    monkeypatch.setenv("SUPERQODE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("SUPERQODE_OLLAMA_PORT", "11434")
    monkeypatch.setenv("SUPERQODE_LMSTUDIO_PORT", "11434")

    ol_digest = "e" * 64
    lm_digest = local_reviewer._openai_identity("lmstudio", "qwen:7b", 11434)
    w_rec = {
        "engine": "ollama",
        "model": "qwen:7b",
        "digest": ol_digest,
        "port": 11434,
        "id": "local-write-" + ol_digest[:16],
        "checked": time.time(),
        "passed": 2,
    }
    r_cross = {
        "engine": "lmstudio",
        "model": "qwen:7b",
        "digest": lm_digest,
        "port": 11434,
        "id": "local-" + lm_digest[:16],
        "checked": time.time(),
    }
    local_writer._save_registry([w_rec])
    local_reviewer._save_registry([r_cross])

    # Clear the temporary writer qualification completely (simulating expiry/clear).
    local_writer.clear_qualified()
    assert local_writer.qualified_for(w_rec["id"]) is None

    # Standalone review MUST still block the same endpoint/model via durable identity ledger.
    with pytest.raises(ValueError, match="Self-review is not allowed"):
        run_quorum_review(
            repo,
            QuorumSpec(members=[r_cross["id"]], policy="severity-gated", max_review_rounds=1),
            builder=w_rec["id"],
            diff_text="+x = 1",
            state_root=tmp_path / "qstate",
        )

    # Also verify an already-expired record on disk (without a pre-existing ledger file)
    # is still caught by standalone review.
    state2 = tmp_path / "state2"
    monkeypatch.setenv("SUPERQODE_STATE_DIR", str(state2))
    expired_writer = dict(w_rec, checked=0.0)
    (state2 / "quorum").mkdir(parents=True, exist_ok=True)
    (state2 / "quorum" / "local-writers.json").write_text(
        json.dumps({"records": [expired_writer]}), encoding="utf-8"
    )
    local_reviewer._save_registry([r_cross])
    assert local_writer.qualified_for(w_rec["id"]) is None
    with pytest.raises(ValueError, match="Self-review is not allowed"):
        run_quorum_review(
            repo,
            QuorumSpec(members=[r_cross["id"]], policy="severity-gated", max_review_rounds=1),
            builder=w_rec["id"],
            diff_text="+x = 1",
            state_root=tmp_path / "qstate2",
        )


# --- Round 4 P2: 15x repeated trickling HTTP deadlines have 0 AttributeError -


def test_r4_p2_repeated_trickling_deadlines_never_raise_attribute_error():
    class TrickleHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length:
                self.rfile.read(length)
            body = b'{"ok":true,"pad":"' + (b"z" * 40) + b'"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                for i in range(len(body)):
                    self.wfile.write(body[i : i + 1])
                    self.wfile.flush()
                    time.sleep(0.04)
            except OSError:
                pass

        def log_message(self, *args):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), TrickleHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        for _ in range(15):
            t0 = time.monotonic()
            with pytest.raises(ValueError, match="timed out"):
                local_reviewer._openai_api(
                    "lmstudio", "/v1/chat/completions", {}, timeout=0.18, port=port
                )
            assert time.monotonic() - t0 < 0.8
    finally:
        srv.shutdown()
        srv.server_close()


# --- Round 5 P0: In-repo state & cross-volume archival preserve open-FD inodes


def test_r5_p0_in_repo_state_and_cross_volume_preserve_open_fd_inode(tmp_path, monkeypatch):
    import errno
    import superqode.quorum.workflow as wf

    cfg = default_workflow_config(builder="codex", reviewers=["grok"], phases=["build"])

    # Case A: Quorum state lives INSIDE the repo checkout (no fault injection).
    # Displaced inode MUST keep st_nlink >= 1 so an editor saving + fsyncing after Apply
    # preserves its changes in the archived original inode.
    repo_a = _init_repo(tmp_path / "repo_a")
    state_a = repo_a / ".superqode" / "quorum"
    res_a = run_workflow(
        repo_a,
        cfg,
        "Fix add",
        state_root=state_a,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            "fixed",
        )[1],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )
    orig_ino_a = (repo_a / "app.py").stat().st_ino
    with (repo_a / "app.py").open("r+", encoding="utf-8") as open_fd:
        applied = apply_workflow(
            repo_a, res_a["run_id"], res_a["candidate_digest"], state_root=state_a
        )
        assert applied["applied"] is True
        assert os.fstat(open_fd.fileno()).st_nlink >= 1
        open_fd.seek(0)
        open_fd.write("def add(a, b):\n    return 888  # editor saved after apply\n")
        open_fd.truncate()
        open_fd.flush()
        os.fsync(open_fd.fileno())
    backups_a = [Path(p) for p in applied.get("pre_apply_backups") or []]
    assert len(backups_a) == 1
    assert backups_a[0].stat().st_ino == orig_ino_a
    assert "editor saved after apply" in backups_a[0].read_text(encoding="utf-8")

    # Case B: Cross-volume archival (EXDEV moving into state_root) falls back to .git on the
    # same filesystem without unlinking the original inode.
    repo_b = _init_repo(tmp_path / "repo_b")
    state_b = tmp_path / "state_b"
    res_b = run_workflow(
        repo_b,
        cfg,
        "Fix add",
        state_root=state_b,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            "fixed",
        )[1],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )
    real_rename = os.rename

    def exdev_on_state_root(src, dst):
        if Path(dst).resolve().is_relative_to(state_b.resolve()):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        return real_rename(src, dst)

    orig_ino_b = (repo_b / "app.py").stat().st_ino
    monkeypatch.setattr(wf.os, "rename", exdev_on_state_root)
    with (repo_b / "app.py").open("r+", encoding="utf-8") as open_fd:
        applied_b = apply_workflow(
            repo_b, res_b["run_id"], res_b["candidate_digest"], state_root=state_b
        )
        assert applied_b["applied"] is True
        assert os.fstat(open_fd.fileno()).st_nlink >= 1
        open_fd.seek(0)
        open_fd.write("def add(a, b):\n    return 999  # cross-volume open fd edit\n")
        open_fd.truncate()
        open_fd.flush()
        os.fsync(open_fd.fileno())
    monkeypatch.setattr(wf.os, "rename", real_rename)
    backups_b = [Path(p) for p in applied_b.get("pre_apply_backups") or []]
    assert len(backups_b) == 1
    assert backups_b[0].stat().st_ino == orig_ino_b
    assert "cross-volume open fd edit" in backups_b[0].read_text(encoding="utf-8")
    assert not list(repo_b.glob(".sq-apply-bak-*"))

    # Case C: If archiving cannot preserve the inode on any same-FS location, Apply aborts
    # and restores the original inode cleanly back at root/app.py.
    repo_c = _init_repo(tmp_path / "repo_c")
    state_c = tmp_path / "state_c"
    res_c = run_workflow(
        repo_c,
        cfg,
        "Fix add",
        state_root=state_c,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            "fixed",
        )[1],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )

    def exdev_on_all_archives(src, dst):
        dst_str = str(dst)
        if "applied_originals" in dst_str or "superqode-apply-originals" in dst_str:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        return real_rename(src, dst)

    orig_ino_c = (repo_c / "app.py").stat().st_ino
    monkeypatch.setattr(wf.os, "rename", exdev_on_all_archives)
    with (repo_c / "app.py").open("r+", encoding="utf-8") as open_fd:
        with pytest.raises(OSError, match="without unlinking its inode"):
            apply_workflow(repo_c, res_c["run_id"], res_c["candidate_digest"], state_root=state_c)
        assert os.fstat(open_fd.fileno()).st_nlink >= 1
    monkeypatch.setattr(wf.os, "rename", real_rename)
    assert (repo_c / "app.py").stat().st_ino == orig_ino_c
    assert "return a - b" in (repo_c / "app.py").read_text(encoding="utf-8")
    assert not list(repo_c.glob(".sq-apply-bak-*"))


# --- Round 5 P1-1: Saving file 1 during file 2's final validation rolls back -


def test_r5_p1_1_save_file1_during_file2_final_validation_aborts_and_restores(
    tmp_path, monkeypatch
):
    repo = _init_repo(tmp_path / "repo")
    (repo / "second.py").write_text("def sub(a, b):\n    return a + b\n", encoding="utf-8")
    _git(repo, "add", "second.py")
    _git(repo, "commit", "-m", "add second")

    state = tmp_path / "state"
    cfg = default_workflow_config(builder="codex", reviewers=["grok"], phases=["build"])
    res = run_workflow(
        repo,
        cfg,
        "Fix both",
        state_root=state,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            (c / "second.py").write_text("def sub(a, b):\n    return a - b\n"),
            "fixed both",
        )[2],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )

    real_read_bytes = Path.read_bytes
    with (repo / "app.py").open("r+", encoding="utf-8") as open_fd1:
        fired = False

        def mutate_file1_on_file2_final_validation(self):
            nonlocal fired
            if not fired and "applied_originals" in self.parts and self.name.endswith("-second.py"):
                fired = True
                open_fd1.seek(0)
                open_fd1.write("def add(a, b):\n    return 321  # saved during file2 validation\n")
                open_fd1.truncate()
                open_fd1.flush()
                os.fsync(open_fd1.fileno())
            return real_read_bytes(self)

        monkeypatch.setattr(Path, "read_bytes", mutate_file1_on_file2_final_validation)
        with pytest.raises(ValueError, match="open file handle"):
            apply_workflow(repo, res["run_id"], res["candidate_digest"], state_root=state)
        monkeypatch.setattr(Path, "read_bytes", real_read_bytes)

    assert fired is True
    assert "saved during file2 validation" in (repo / "app.py").read_text(encoding="utf-8")
    assert "return a + b" in (repo / "second.py").read_text(encoding="utf-8")


# --- Round 5 P1-2: Legacy/expired writer clear & pruning still block self-review


def test_r5_p1_2_legacy_writer_clear_and_expiry_pruning_block_self_review(tmp_path, monkeypatch):
    repo = _init_repo(tmp_path / "repo")
    monkeypatch.setenv("SUPERQODE_OLLAMA_PORT", "11434")
    monkeypatch.setenv("SUPERQODE_LMSTUDIO_PORT", "11434")

    ol_digest = "f" * 64
    lm_digest = local_reviewer._openai_identity("lmstudio", "qwen:7b", 11434)
    w_id = "local-write-" + ol_digest[:16]
    r_cross = {
        "engine": "lmstudio",
        "model": "qwen:7b",
        "digest": lm_digest,
        "port": 11434,
        "id": "local-" + lm_digest[:16],
        "checked": time.time(),
    }

    # Case A: origin/main legacy `ollama-writer.json` (no engine field, no ledger yet),
    # then cleared via `local_writer.clear_qualified()`.
    state_a = tmp_path / "state_a"
    monkeypatch.setenv("SUPERQODE_STATE_DIR", str(state_a))
    qdir_a = state_a / "quorum"
    qdir_a.mkdir(parents=True, exist_ok=True)
    (qdir_a / "ollama-writer.json").write_text(
        json.dumps(
            {
                "model": "qwen:7b",
                "digest": ol_digest,
                "port": 11434,
                "id": w_id,
                "checked": time.time(),
                "passed": 2,
            }
        ),
        encoding="utf-8",
    )
    local_reviewer._save_registry([r_cross])
    local_writer.clear_qualified()
    assert not (qdir_a / "ollama-writer.json").exists()
    with pytest.raises(ValueError, match="Self-review is not allowed"):
        run_quorum_review(
            repo,
            QuorumSpec(members=[r_cross["id"]], policy="severity-gated", max_review_rounds=1),
            builder=w_id,
            diff_text="+x = 1",
            state_root=tmp_path / "qstate_a",
        )

    # Case B: 8ae8c8c7a-style `local-writers.json` with expired record, pruned when a
    # different writer is saved (no pre-existing ledger).
    state_b = tmp_path / "state_b"
    monkeypatch.setenv("SUPERQODE_STATE_DIR", str(state_b))
    qdir_b = state_b / "quorum"
    qdir_b.mkdir(parents=True, exist_ok=True)
    (qdir_b / "local-writers.json").write_text(
        json.dumps(
            {
                "generation": 1,
                "records": [
                    {
                        "engine": "ollama",
                        "model": "qwen:7b",
                        "digest": ol_digest,
                        "port": 11434,
                        "id": w_id,
                        "checked": 0.0,
                        "passed": 2,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    other_digest = "a" * 64
    local_writer._save_registry(
        [
            {
                "engine": "ollama",
                "model": "llama3:8b",
                "digest": other_digest,
                "port": 11434,
                "id": "local-write-" + other_digest[:16],
                "checked": time.time(),
                "passed": 2,
            }
        ]
    )
    local_reviewer._save_registry([r_cross])
    with pytest.raises(ValueError, match="Self-review is not allowed"):
        run_quorum_review(
            repo,
            QuorumSpec(members=[r_cross["id"]], policy="severity-gated", max_review_rounds=1),
            builder=w_id,
            diff_text="+x = 1",
            state_root=tmp_path / "qstate_b",
        )


# --- Round 5 P1-3: Deeply nested long paths archive & roll back cleanly ------


def test_r5_p1_3_long_nested_paths_archive_and_rollback_cleanly(tmp_path, monkeypatch):
    import errno
    import superqode.quorum.workflow as wf

    deep_rel = (
        "/".join(["segment_" + str(i).zfill(2) + "_" + ("x" * 28) for i in range(8)]) + "/target.py"
    )
    assert len(deep_rel) > 280  # exceeds 255-byte NAME_MAX if flattened naively

    # Case A: Normal Apply succeeds with bounded archive filename (no ENAMETOOLONG)
    repo_a = _init_repo(tmp_path / "repo_a")
    deep_file_a = repo_a / deep_rel
    deep_file_a.parent.mkdir(parents=True, exist_ok=True)
    deep_file_a.write_text("VALUE = 1\n", encoding="utf-8")
    _git(repo_a, "add", deep_rel)
    _git(repo_a, "commit", "-m", "add deep file")

    state_a = tmp_path / "state_a"
    cfg = default_workflow_config(builder="codex", reviewers=["grok"], phases=["build"])
    res_a = run_workflow(
        repo_a,
        cfg,
        "Update both",
        state_root=state_a,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            (c / deep_rel).write_text("VALUE = 2\n"),
            "updated both",
        )[2],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )
    applied = apply_workflow(repo_a, res_a["run_id"], res_a["candidate_digest"], state_root=state_a)
    assert applied["applied"] is True
    assert "VALUE = 2" in deep_file_a.read_text(encoding="utf-8")
    backups = applied.get("pre_apply_backups") or []
    assert len(backups) == 2
    assert all(len(Path(p).name) <= 80 for p in backups)

    # Case B: Failure while archiving file 2 cleanly rolls back BOTH file 1 and file 2
    repo_b = _init_repo(tmp_path / "repo_b")
    deep_file_b = repo_b / deep_rel
    deep_file_b.parent.mkdir(parents=True, exist_ok=True)
    deep_file_b.write_text("VALUE = 1\n", encoding="utf-8")
    _git(repo_b, "add", deep_rel)
    _git(repo_b, "commit", "-m", "add deep file")

    state_b = tmp_path / "state_b"
    res_b = run_workflow(
        repo_b,
        cfg,
        "Update both",
        state_root=state_b,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            (c / deep_rel).write_text("VALUE = 2\n"),
            "updated both",
        )[2],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )
    real_rename = os.rename
    archive_renames = 0

    def fail_second_archive(src, dst):
        nonlocal archive_renames
        if "applied_originals" in str(dst):
            archive_renames += 1
            if archive_renames == 2:
                raise OSError(errno.ENAMETOOLONG, "File name too long")
        return real_rename(src, dst)

    monkeypatch.setattr(wf.os, "rename", fail_second_archive)
    with pytest.raises(OSError, match="without unlinking its inode"):
        apply_workflow(repo_b, res_b["run_id"], res_b["candidate_digest"], state_root=state_b)
    monkeypatch.setattr(wf.os, "rename", real_rename)

    assert "return a - b" in (repo_b / "app.py").read_text(encoding="utf-8")
    assert "VALUE = 1" in deep_file_b.read_text(encoding="utf-8")
    assert not list(repo_b.rglob(".sq-apply-bak-*"))


# --- Round 6 P1: Coordinated kqueue cutoff catches separate-process saves ----


def _spawn_open_fd_editor(target_path: Path, payload: str) -> subprocess.Popen:
    """Spawn a separate OS process that opens `target_path` r+ and waits for a line on stdin
    before writing `payload`, calling fsync(), closing, and printing 'DONE'."""
    script = (
        "import os, sys\n"
        "p, msg = sys.argv[1], sys.argv[2]\n"
        "f = open(p, 'r+', encoding='utf-8')\n"
        "print('READY', flush=True)\n"
        "sys.stdin.readline()\n"
        "f.seek(0)\n"
        "f.write(msg)\n"
        "f.truncate()\n"
        "f.flush()\n"
        "os.fsync(f.fileno())\n"
        "f.close()\n"
        "print('DONE', flush=True)\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", script, str(target_path), payload],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None
    assert proc.stdout.readline().strip() == "READY"
    return proc


def _trigger_editor_save(proc: subprocess.Popen) -> None:
    assert proc.stdin is not None and proc.stdout is not None
    proc.stdin.write("SAVE\n")
    proc.stdin.flush()
    assert proc.stdout.readline().strip() == "DONE"
    proc.wait(timeout=10)


@pytest.mark.parametrize(
    "timing",
    ["dest_check", "forward_backup", "reverse_backup", "metadata_stat"],
)
def test_r6_p1_kqueue_cutoff_catches_separate_process_saves_across_every_validation_phase(
    tmp_path, monkeypatch, timing
):
    repo = _init_repo(tmp_path / f"repo_{timing}")
    (repo / "second.py").write_text("def sub(a, b):\n    return a + b\n", encoding="utf-8")
    _git(repo, "add", "second.py")
    _git(repo, "commit", "-m", "add second")

    state = tmp_path / f"state_{timing}"
    cfg = default_workflow_config(builder="codex", reviewers=["grok"], phases=["build"])
    res = run_workflow(
        repo,
        cfg,
        "Fix both",
        state_root=state,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            (c / "second.py").write_text("def sub(a, b):\n    return a - b\n"),
            "fixed both",
        )[2],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )

    marker = f"separate process edit during {timing}"
    editor_proc = _spawn_open_fd_editor(
        repo / "app.py",
        f"def add(a, b):\n    return 909  # {marker}\n",
    )
    real_read_bytes = Path.read_bytes
    real_stat = Path.stat
    second_backup_reads = 0
    second_dest_reads = 0
    second_backup_stats = 0
    fired = False

    def hooked_read_bytes(self):
        nonlocal second_backup_reads, second_dest_reads, fired
        if not fired:
            if (
                timing == "dest_check"
                and self == repo / "second.py"
                and list((state / res["repo_id"] / "applied_originals" / res["run_id"]).glob("*"))
            ):
                second_dest_reads += 1
                if second_dest_reads == 1:
                    fired = True
                    _trigger_editor_save(editor_proc)
            elif "applied_originals" in self.parts and self.name.endswith("-second.py"):
                second_backup_reads += 1
                if (timing == "forward_backup" and second_backup_reads == 1) or (
                    timing == "reverse_backup" and second_backup_reads == 2
                ):
                    fired = True
                    _trigger_editor_save(editor_proc)
        return real_read_bytes(self)

    def hooked_stat(self, *args, **kwargs):
        nonlocal second_backup_stats, fired
        if (
            not fired
            and timing == "metadata_stat"
            and "applied_originals" in self.parts
            and self.name.endswith("-second.py")
        ):
            second_backup_stats += 1
            if second_backup_stats == 2:
                fired = True
                _trigger_editor_save(editor_proc)
        return real_stat(self, *args, **kwargs)

    try:
        monkeypatch.setattr(Path, "read_bytes", hooked_read_bytes)
        monkeypatch.setattr(Path, "stat", hooked_stat)
        with pytest.raises(ValueError, match="open file handle"):
            apply_workflow(repo, res["run_id"], res["candidate_digest"], state_root=state)
    finally:
        monkeypatch.setattr(Path, "read_bytes", real_read_bytes)
        monkeypatch.setattr(Path, "stat", real_stat)
        if editor_proc.poll() is None:
            editor_proc.kill()
            editor_proc.wait(timeout=5)

    assert fired is True
    assert marker in (repo / "app.py").read_text(encoding="utf-8")
    assert "return a + b" in (repo / "second.py").read_text(encoding="utf-8")


def test_r6_p1_post_cutoff_separate_process_save_explicitly_surfaced(tmp_path, monkeypatch):
    import superqode.quorum.workflow as wf

    cfg = default_workflow_config(builder="codex", reviewers=["grok"], phases=["build"])

    # Case A: Editor saves after the atomic cutoff, during post-apply cleanup before return.
    repo_a = _init_repo(tmp_path / "repo_a")
    state_a = tmp_path / "state_a"
    res_a = run_workflow(
        repo_a,
        cfg,
        "Fix add",
        state_root=state_a,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            "fixed",
        )[1],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )
    editor_a = _spawn_open_fd_editor(
        repo_a / "app.py",
        "def add(a, b):\n    return 701  # post-cutoff before return\n",
    )
    real_remove = wf._remove_build_worktree

    def remove_then_editor_saves(root, tree):
        real_remove(root, tree)
        _trigger_editor_save(editor_a)

    monkeypatch.setattr(wf, "_remove_build_worktree", remove_then_editor_saves)
    try:
        applied_a = apply_workflow(
            repo_a, res_a["run_id"], res_a["candidate_digest"], state_root=state_a
        )
    finally:
        monkeypatch.setattr(wf, "_remove_build_worktree", real_remove)
        if editor_a.poll() is None:
            editor_a.kill()
            editor_a.wait(timeout=5)

    assert applied_a["applied"] is True
    assert applied_a["apply_warning"]
    assert len(applied_a["concurrent_archived_edits"]) == 1
    assert applied_a["concurrent_archived_edits"][0]["path"] == "app.py"
    backup_a = Path(applied_a["concurrent_archived_edits"][0]["backup_path"])
    assert "post-cutoff before return" in backup_a.read_text(encoding="utf-8")

    # Case B: Editor saves AFTER apply_workflow() already returned -> load_workflow_run()
    # and list_workflow_runs() dynamically surface the concurrent archived edit.
    repo_b = _init_repo(tmp_path / "repo_b")
    state_b = tmp_path / "state_b"
    res_b = run_workflow(
        repo_b,
        cfg,
        "Fix add",
        state_root=state_b,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            "fixed",
        )[1],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )
    editor_b = _spawn_open_fd_editor(
        repo_b / "app.py",
        "def add(a, b):\n    return 702  # post-return save\n",
    )
    try:
        applied_b = apply_workflow(
            repo_b, res_b["run_id"], res_b["candidate_digest"], state_root=state_b
        )
        assert applied_b["applied"] is True
        assert applied_b["apply_warning"] == ""
        assert applied_b["concurrent_archived_edits"] == []
        _trigger_editor_save(editor_b)
    finally:
        if editor_b.poll() is None:
            editor_b.kill()
            editor_b.wait(timeout=5)

    reloaded = wf.load_workflow_run(repo_b, res_b["run_id"], state_root=state_b)
    assert reloaded is not None
    assert reloaded["apply_warning"]
    assert len(reloaded["concurrent_archived_edits"]) == 1
    assert "post-return save" in Path(
        reloaded["concurrent_archived_edits"][0]["backup_path"]
    ).read_text(encoding="utf-8")
    listed = wf.list_workflow_runs(repo_b, state_root=state_b)
    assert listed and listed[0]["apply_warning"]
    assert len(listed[0]["concurrent_archived_edits"]) == 1


# --- Round 7 P0: Deleting a workflow run preserves pre-apply recovery archives


def test_r7_p0_deleting_run_preserves_pre_apply_recovery_archives(tmp_path):
    from superqode.desktop_service.quorum_service import QuorumDesktopService

    cfg = default_workflow_config(builder="codex", reviewers=["grok"], phases=["build"])

    class _FakeService:
        def __init__(self, root_dir: Path, project_path: Path):
            self.root = root_dir
            self._project = project_path

        def project(self, _pid: str) -> str:
            return str(self._project)

    # Case A: New run stores recovery archives outside `run_dir` so delete never touches them.
    repo_a = _init_repo(tmp_path / "repo_a")
    state_root_a = tmp_path / "svc_a"
    quorum_state_a = state_root_a / "quorum"
    res_a = run_workflow(
        repo_a,
        cfg,
        "Fix add",
        state_root=quorum_state_a,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            "fixed",
        )[1],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )
    orig_ino_a = (repo_a / "app.py").stat().st_ino
    editor_a = _spawn_open_fd_editor(
        repo_a / "app.py",
        "def add(a, b):\n    return 601  # sole surviving human edit\n",
    )
    try:
        applied_a = apply_workflow(
            repo_a, res_a["run_id"], res_a["candidate_digest"], state_root=quorum_state_a
        )
        _trigger_editor_save(editor_a)
    finally:
        if editor_a.poll() is None:
            editor_a.kill()
            editor_a.wait(timeout=5)

    backup_a = Path(applied_a["pre_apply_backups"][0])
    run_dir_a = quorum_state_a / res_a["repo_id"] / res_a["run_id"]
    assert not backup_a.resolve().is_relative_to(run_dir_a.resolve())

    handler_a = QuorumDesktopService(_FakeService(state_root_a, repo_a))
    deleted_a = handler_a.workflow_delete({"project": "p1", "run_id": res_a["run_id"]})
    assert deleted_a["deleted"] is True
    assert not run_dir_a.exists()
    assert backup_a.is_file()
    assert backup_a.stat().st_ino == orig_ino_a
    assert "sole surviving human edit" in backup_a.read_text(encoding="utf-8")

    # Case B: Legacy run with `applied_originals/` inside `run_dir` relocates archive before rmtree.
    repo_b = _init_repo(tmp_path / "repo_b")
    state_root_b = tmp_path / "svc_b"
    quorum_state_b = state_root_b / "quorum"
    res_b = run_workflow(
        repo_b,
        cfg,
        "Fix add",
        state_root=quorum_state_b,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            "fixed",
        )[1],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )
    run_dir_b = quorum_state_b / res_b["repo_id"] / res_b["run_id"]
    legacy_dir = run_dir_b / "applied_originals"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    legacy_file = legacy_dir / "0000-abcd-legacy-app.py"
    legacy_file.write_text("legacy human edit\n", encoding="utf-8")
    legacy_ino = legacy_file.stat().st_ino

    handler_b = QuorumDesktopService(_FakeService(state_root_b, repo_b))
    deleted_b = handler_b.workflow_delete({"project": "p1", "run_id": res_b["run_id"]})
    assert deleted_b["deleted"] is True
    assert not run_dir_b.exists()
    preserved_dir = Path(deleted_b["preserved_archive"])
    relocated = preserved_dir / "0000-abcd-legacy-app.py"
    assert relocated.is_file()
    assert relocated.stat().st_ino == legacy_ino
    assert "legacy human edit" in relocated.read_text(encoding="utf-8")


# --- Round 7 P1-1: Save during final archive scan still emits warning + audit


def test_r7_p1_1_save_during_final_archive_scan_emits_warning_and_audit(tmp_path, monkeypatch):
    import superqode.quorum.workflow as wf

    repo = _init_repo(tmp_path / "repo")
    (repo / "second.py").write_text("def sub(a, b):\n    return a + b\n", encoding="utf-8")
    _git(repo, "add", "second.py")
    _git(repo, "commit", "-m", "add second")

    state = tmp_path / "state"
    cfg = default_workflow_config(builder="codex", reviewers=["grok"], phases=["build"])
    res = run_workflow(
        repo,
        cfg,
        "Fix both",
        state_root=state,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            (c / "second.py").write_text("def sub(a, b):\n    return a - b\n"),
            "fixed both",
        )[2],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )

    editor = _spawn_open_fd_editor(
        repo / "app.py",
        "def add(a, b):\n    return 602  # saved during final archive scan\n",
    )
    in_archive_scan = False
    fired = False
    real_detect = wf._detect_concurrent_archived_edits
    real_read_bytes = Path.read_bytes

    def wrapped_detect(records, *, watcher=None):
        nonlocal in_archive_scan
        in_archive_scan = True
        try:
            return real_detect(records, watcher=watcher)
        finally:
            in_archive_scan = False

    def hooked_read_bytes(self):
        nonlocal fired
        if in_archive_scan and not fired and self.name.endswith("-second.py"):
            fired = True
            _trigger_editor_save(editor)
        return real_read_bytes(self)

    monkeypatch.setattr(wf, "_detect_concurrent_archived_edits", wrapped_detect)
    monkeypatch.setattr(Path, "read_bytes", hooked_read_bytes)
    try:
        applied = apply_workflow(repo, res["run_id"], res["candidate_digest"], state_root=state)
    finally:
        monkeypatch.setattr(wf, "_detect_concurrent_archived_edits", real_detect)
        monkeypatch.setattr(Path, "read_bytes", real_read_bytes)
        if editor.poll() is None:
            editor.kill()
            editor.wait(timeout=5)

    assert fired is True
    assert applied["applied"] is True
    assert applied["apply_warning"]
    assert len(applied["concurrent_archived_edits"]) == 1
    assert applied["concurrent_archived_edits"][0]["path"] == "app.py"
    actions = [ev.get("action") for ev in applied.get("events") or []]
    assert "apply_concurrent_archived_edit" in actions
    backup = Path(applied["concurrent_archived_edits"][0]["backup_path"])
    assert "saved during final archive scan" in backup.read_text(encoding="utf-8")


# --- Round 7 P1-2: Kernel watcher init/registration/poll failures fail closed


@pytest.mark.parametrize("failure_mode", ["init", "watch_backup", "watch_dest", "poll"])
def test_r7_p1_2_kqueue_watcher_failures_abort_and_roll_back_cleanly(
    tmp_path, monkeypatch, failure_mode
):
    import errno
    import superqode.quorum.workflow as wf

    repo = _init_repo(tmp_path / f"repo_{failure_mode}")
    (repo / "second.py").write_text("def sub(a, b):\n    return a + b\n", encoding="utf-8")
    _git(repo, "add", "second.py")
    _git(repo, "commit", "-m", "add second")

    state = tmp_path / f"state_{failure_mode}"
    cfg = default_workflow_config(builder="codex", reviewers=["grok"], phases=["build"])
    res = run_workflow(
        repo,
        cfg,
        "Fix both",
        state_root=state,
        writer_invoker=lambda m, p, c, t: (
            (c / "app.py").write_text("def add(a, b):\n    return a + b\n"),
            (c / "second.py").write_text("def sub(a, b):\n    return a - b\n"),
            "fixed both",
        )[2],
        invoker=lambda m, p, c, t: json.dumps({"verdict": "APPROVE", "summary": "ok"}),
    )

    if failure_mode == "init":
        monkeypatch.setattr(
            wf.select,
            "kqueue",
            lambda: (_ for _ in ()).throw(OSError(errno.EMFILE, "Too many open files")),
        )
    elif failure_mode == "watch_backup":
        monkeypatch.setattr(
            wf._VnodeMutationWatcher,
            "watch_backup",
            lambda self, path, rel: (_ for _ in ()).throw(
                OSError(errno.EMFILE, "Too many open files")
            ),
        )
    elif failure_mode == "watch_dest":
        monkeypatch.setattr(
            wf._VnodeMutationWatcher,
            "watch_dest",
            lambda self, path, rel: (_ for _ in ()).throw(
                OSError(errno.EMFILE, "Too many open files")
            ),
        )
    elif failure_mode == "poll":
        monkeypatch.setattr(
            wf._VnodeMutationWatcher,
            "poll_mutated",
            lambda self, *, backups_only=False: (_ for _ in ()).throw(
                OSError(errno.EIO, "Input/output error")
            ),
        )

    with pytest.raises(OSError):
        apply_workflow(repo, res["run_id"], res["candidate_digest"], state_root=state)

    assert "return a - b" in (repo / "app.py").read_text(encoding="utf-8")
    assert "return a + b" in (repo / "second.py").read_text(encoding="utf-8")
    assert not list(repo.glob(".sq-apply-bak-*"))
