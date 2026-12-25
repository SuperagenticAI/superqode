"""Quorum native CLI failures must surface actionable quota/auth/rate-limit messages.

SuperQode is a thin wrapper over the user's own subscription CLIs: when a vendor
CLI reports exhausted usage, a missing sign-in, or transient throttling, the run
must fail closed with a message that says exactly what happened and what to do.
"""

from __future__ import annotations

import os

import pytest

from superqode.quorum.adapters import (
    NativeCLIError,
    classify_cli_failure,
    invoke_native_cli,
    invoke_native_cli_write,
)


def test_quota_exhausted_codex():
    err = classify_cli_failure("codex", 1, "You've hit your usage limit. Try again at 5:00 PM.")
    assert isinstance(err, NativeCLIError)
    assert err.kind == "quota_exhausted"
    assert "Codex subscription usage is exhausted" in str(err)
    assert "usage limit" in err.detail
    assert "choose another agent" in str(err)


def test_grok_weekly_limit_hides_session_and_preserves_reset():
    err = classify_cli_failure(
        "grok", 1, "session_id=private\nError: Weekly usage limit reached. It resets in 1 day."
    )
    assert err.kind == "quota_exhausted"
    assert "in 1 day" in str(err) and "session_id" not in str(err)


def test_quota_exhausted_claude_and_gemini():
    claude = classify_cli_failure("claude", 1, "Claude AI usage limit reached|1750000000")
    assert claude.kind == "quota_exhausted"
    assert "Claude subscription usage is exhausted" in str(claude)
    gemini = classify_cli_failure("gemini", 1, "RESOURCE_EXHAUSTED: Quota exceeded for metric")
    assert gemini.kind == "quota_exhausted"
    assert "Gemini subscription usage is exhausted" in str(gemini)


def test_auth_required_message():
    err = classify_cli_failure("codex", 1, "Not logged in. Please run /login to sign in.")
    assert err.kind == "auth_required"
    assert "not signed in" in str(err)
    assert "codex login" in str(err)
    assert "never reads or stores vendor credentials" in str(err)


def test_rate_limited_message():
    err = classify_cli_failure("grok", 1, "429 Too Many Requests — retry after 30s")
    assert err.kind == "rate_limited"
    assert "temporarily rate-limiting" in str(err)
    assert "resume the run" in str(err)


def test_generic_failure_keeps_legacy_format():
    err = classify_cli_failure("codex", 1, "boom")
    assert err.kind == "cli_error"
    assert str(err) == "codex exited with code 1: boom"


def _stub_cli(tmp_path, monkeypatch, name: str, stderr: str) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir(exist_ok=True)
    stub = fake_bin / name
    stub.write_text(f"#!/bin/sh\necho '{stderr}' >&2\nexit 1\n")
    stub.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake_bin}:{os.environ.get('PATH', '')}")
    monkeypatch.setenv("HOME", str(tmp_path / "empty-home"))


def test_reviewer_quota_failure_end_to_end(tmp_path, monkeypatch):
    _stub_cli(tmp_path, monkeypatch, "codex", "You have hit your usage limit")
    with pytest.raises(NativeCLIError) as excinfo:
        invoke_native_cli("codex", "review", tmp_path)
    assert excinfo.value.kind == "quota_exhausted"
    assert "usage is exhausted" in str(excinfo.value)


def test_writer_quota_failure_end_to_end(tmp_path, monkeypatch):
    _stub_cli(tmp_path, monkeypatch, "codex", "insufficient_quota: usage exhausted")
    with pytest.raises(NativeCLIError) as excinfo:
        invoke_native_cli_write("codex", "build", tmp_path)
    assert excinfo.value.kind == "quota_exhausted"
    assert "choose another agent" in str(excinfo.value)


def test_writer_auth_failure_end_to_end(tmp_path, monkeypatch):
    _stub_cli(tmp_path, monkeypatch, "codex", "401 Unauthorized: please authenticate")
    with pytest.raises(NativeCLIError) as excinfo:
        invoke_native_cli_write("codex", "build", tmp_path)
    assert excinfo.value.kind == "auth_required"
    assert "not signed in" in str(excinfo.value)


def test_headless_review_denial(tmp_path, monkeypatch):
    _stub_cli(tmp_path, monkeypatch, "agy", "unused")
    (tmp_path / "bin" / "agy").write_text(
        '#!/bin/sh\nif [ "$1" = "--version" ]; then echo 1.6.3; exit 0; fi\n'
        "echo 'agy: no output produced — a tool was auto-denied' >&2\n"
    )
    with pytest.raises(RuntimeError, match="denied in headless mode"):
        invoke_native_cli("antigravity", "review", tmp_path)


def test_hanging_cli_with_quota_diagnostic(tmp_path):
    import sys
    from superqode.quorum.adapters import _run_cli_process

    with pytest.raises(NativeCLIError) as err:
        _run_cli_process(
            [
                sys.executable,
                "-c",
                "import sys,time;print('Free usage limit reached', file=sys.stderr, flush=True);time.sleep(30)",
            ],
            cwd=tmp_path,
            env=dict(os.environ),
            timeout_s=1,
            cancel_event=None,
            label="opencode",
        )
    assert err.value.kind == "quota_exhausted"
    assert "OpenCode" in str(err.value)


def test_cli_cannot_consume_desktop_input(monkeypatch, tmp_path):
    import subprocess
    import sys
    from superqode.quorum import adapters

    launch = subprocess.Popen

    def check_input(*args, **kwargs):
        assert kwargs.get("stdin") == subprocess.DEVNULL
        return launch(*args, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", check_input)
    proc = adapters._run_cli_process(
        [sys.executable, "-c", "import sys; assert sys.stdin.read() == ''"],
        cwd=tmp_path,
        env=dict(os.environ),
        timeout_s=3,
        cancel_event=None,
        label="test",
    )
    assert proc.returncode == 0
