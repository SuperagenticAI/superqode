"""Real delivery.credential_split evidence, pass^k repeats and agent card freshness."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace

import pytest

from test_factory_definition import project, rewrite  # noqa: F401
from test_factory_verification import completed, make_completed, simulated_probes  # noqa: F401
from superqode.factory import delivery, protection, verification
from superqode.gauge.agent_card import agent_card_fresh, agent_card_measure, card_binding
from superqode.pipy.tools import host


def test_strip_removes_push_credentials_and_keeps_ordinary_variables():
    env = {
        "PATH": "/usr/bin",
        "HOME": "/home/dev",
        "LANG": "en_GB.UTF-8",
        "VIRTUAL_ENV": "/tmp/venv",
        "NODE_OPTIONS": "--max-old-space-size=4096",
        "OPENAI_API_KEY": "model-key",
        "GH_TOKEN": "x",
        "GITHUB_TOKEN": "x",
        "GITHUB_PERSONAL_ACCESS_TOKEN": "x",
        "SSH_AUTH_SOCK": "/tmp/agent.sock",
        "GIT_ASKPASS": "/usr/bin/askpass",
        "GIT_CONFIG_KEY_0": "credential.helper",
        "TWINE_PASSWORD": "x",
        "NPM_TOKEN": "x",
        "POETRY_PYPI_TOKEN_PYPI": "x",
    }
    cleaned = protection.strip_push_credentials(env)
    for kept in ("PATH", "HOME", "LANG", "VIRTUAL_ENV", "NODE_OPTIONS", "OPENAI_API_KEY"):
        assert cleaned[kept] == env[kept]
    assert not set(protection.push_credential_names(cleaned))
    assert cleaned["GIT_CONFIG_GLOBAL"] == os.devnull
    assert cleaned["GIT_CONFIG_NOSYSTEM"] == "1"
    assert cleaned["GIT_TERMINAL_PROMPT"] == "0"
    assert protection.push_credential_names(env) == sorted(
        name
        for name in env
        if name not in {"PATH", "HOME", "LANG", "VIRTUAL_ENV", "NODE_OPTIONS", "OPENAI_API_KEY"}
    )


def test_worker_scope_strips_shell_environment_only_inside_the_scope(tmp_path):
    env = {"GH_TOKEN": "x", "PROJECT_SETTING": "1"}
    assert host.prepare_env(env) == env
    with protection.worker_scope(tmp_path, tmp_path):
        inside = host.prepare_env(env)
    assert "GH_TOKEN" not in inside and inside["PROJECT_SETTING"] == "1"
    assert host.prepare_env(env) == env


def _order(*metadata):
    return SimpleNamespace(
        artifacts=[
            SimpleNamespace(kind="workspace", metadata={"scope": "task", **m}) for m in metadata
        ],
        events=(),
    )


def test_provenance_reports_credential_split_only_with_evidence(monkeypatch):
    monkeypatch.setattr(protection, "flags", lambda order: [])
    good = {"credential_boundary": protection.CREDENTIAL_BOUNDARY}
    assert protection.provenance(_order(good, good))["credential_split"] is True
    assert protection.provenance(_order(good, {}))["credential_split"] is False
    assert protection.provenance(_order())["credential_split"] is False


def test_task_workspaces_record_the_boundary_and_stripped_names(completed):  # noqa: F811
    root, store, run_id = completed
    tasks = [
        a
        for a in store.get(run_id).artifacts
        if a.kind == "workspace" and a.metadata.get("scope") == "task"
    ]
    assert tasks
    for artifact in tasks:
        assert artifact.metadata["credential_boundary"] == protection.CREDENTIAL_BOUNDARY
        assert isinstance(artifact.metadata["stripped_credentials"], list)


def test_missing_credential_evidence_holds_and_reports_false(
    completed,
    simulated_probes,
    monkeypatch,  # noqa: F811
):
    root, store, run_id = completed
    real = protection.provenance

    def without_evidence(order):
        return {**real(order), "credential_split": False}

    monkeypatch.setattr(protection, "provenance", without_evidence)
    record = verification.verify_factory(run_id, root=root)["record"]
    measures = {m["id"]: m for m in record["measures"]}
    assert measures["delivery.credential_split"]["value"] is False
    assert record["decision"]["verdict"] == "hold"
    assert any("push credentials" in r for r in record["decision"]["reasons"])
    assert delivery.credential_split(record) is False


def test_delivery_credential_split_reads_the_measure():
    assert delivery.credential_split(None) is False
    assert delivery.credential_split({"measures": []}) is False
    assert (
        delivery.credential_split(
            {"measures": [{"id": "delivery.credential_split", "value": True}]}
        )
        is True
    )


def test_flaky_case_holds_and_lowers_pass_hat_k(completed, monkeypatch):  # noqa: F811
    root, store, run_id = completed
    calls = []

    def flaky(argv, *, candidate, scratch, stdin, deadline):
        calls.append(argv)
        if argv[1] == "-c":
            out = "superqode-verifier-ready\n"
        else:
            out = "43\n" if len(calls) == 2 else "0\n"
        return {"kind": "completed", "backend": "sim", "returncode": 0, "stdout": out, "stderr": ""}

    monkeypatch.setattr(verification, "run_python_probe", flaky)
    record = verification.verify_factory(run_id, root=root, repeats=2)["record"]
    pass_hat_k = next(m for m in record["measures"] if m["id"] == "reliability.pass_hat_k")
    assert pass_hat_k["value"] == 0 and pass_hat_k["k"] == 2
    assert record["decision"]["verdict"] == "hold"
    assert any("not stable across 2 attempts" in r for r in record["decision"]["reasons"])


def test_single_attempt_reports_no_pass_hat_k(completed, simulated_probes):  # noqa: F811
    root, store, run_id = completed
    record = verification.verify_factory(run_id, root=root, repeats=1)["record"]
    assert not any(m["id"] == "reliability.pass_hat_k" for m in record["measures"])


def test_incomplete_repeats_hold_and_omit_pass_hat_k(completed, monkeypatch):  # noqa: F811
    root, store, run_id = completed
    calls = []

    def interrupted(argv, *, candidate, scratch, stdin, deadline):
        calls.append(argv)
        if argv[1] == "-c":
            return {
                "kind": "completed",
                "backend": "sim",
                "returncode": 0,
                "stdout": "superqode-verifier-ready\n",
                "stderr": "",
            }
        if len(calls) == 3:
            raise ValueError("repeat interrupted")
        return {
            "kind": "completed",
            "backend": "sim",
            "returncode": 0,
            "stdout": "43\n",
            "stderr": "",
        }

    monkeypatch.setattr(verification, "run_python_probe", interrupted)
    result = verification.verify_factory(run_id, root=root, repeats=2)
    assert result["report"]["attempts_completed"] == 1
    record = result["record"]
    assert not any(m["id"] == "reliability.pass_hat_k" for m in record["measures"])
    assert record["decision"]["verdict"] == "hold"
    assert any(
        "not every repeated acceptance attempt produced a result" in r
        for r in record["decision"]["reasons"]
    )


def test_worker_shell_env_strips_credentials_even_under_inherit_policy(tmp_path, monkeypatch):
    from superqode.tools import env_policy

    monkeypatch.setenv("SUPERQODE_SHELL_ENV_POLICY", "inherit")
    monkeypatch.setenv("GH_TOKEN", "x")
    monkeypatch.setenv("SSH_AUTH_SOCK", "/tmp/agent.sock")
    outside = env_policy.build_shell_env()
    assert outside is None or outside.get("GH_TOKEN") == "x"
    with protection.worker_scope(tmp_path, tmp_path):
        inside = env_policy.build_shell_env()
    assert inside is not None
    assert "GH_TOKEN" not in inside and "SSH_AUTH_SOCK" not in inside
    assert inside["GIT_CONFIG_GLOBAL"] == os.devnull
    assert inside["GIT_TERMINAL_PROMPT"] == "0"


async def test_codegem_spawn_strips_worker_credentials(tmp_path, monkeypatch):
    from superqode.codegem import tools as codegem_tools

    captured = {}

    async def fake_exec(*argv, **kwargs):
        captured.update(kwargs.get("env") or {})
        raise RuntimeError("stop before launch")

    monkeypatch.setenv("GH_TOKEN", "x")
    monkeypatch.setenv("SSH_AUTH_SOCK", "/tmp/agent.sock")
    monkeypatch.setattr(codegem_tools.asyncio, "create_subprocess_exec", fake_exec)
    with protection.worker_scope(tmp_path, tmp_path):
        with pytest.raises(RuntimeError, match="stop before launch"):
            await codegem_tools._process(["true"], tmp_path, {})
    assert "GH_TOKEN" not in captured and "SSH_AUTH_SOCK" not in captured
    assert captured["GIT_TERMINAL_PROMPT"] == "0"


def test_worker_sandbox_hides_on_disk_credentials_with_network(tmp_path, monkeypatch):
    from superqode.sandbox import local_sandbox

    home = tmp_path / "home"
    (home / ".ssh").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(local_sandbox, "_backend_for_platform", lambda: "seatbelt")
    with protection.worker_scope(tmp_path, tmp_path, allow_network=True):
        plan = local_sandbox.build_sandboxed_command("true", tmp_path, mode="workspace-write")
    profile = plan.argv[2]
    assert f'(deny file-read* file-write* (subpath "{home / ".ssh"}"))' in profile


def test_network_with_unmasked_host_credentials_withholds_boundary(tmp_path, monkeypatch):
    from superqode.sandbox import local_sandbox
    from superqode.workorders.runner import _credential_boundary_evidence

    home = tmp_path / "home"
    (home / ".ssh").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(local_sandbox, "_backend_for_platform", lambda: "none")
    evidence = _credential_boundary_evidence(allow_network=True)
    assert "credential_boundary" not in evidence
    assert "credential_boundary" in _credential_boundary_evidence(allow_network=False)


@pytest.mark.parametrize("bad", [0, 6, True, "2"])
def test_repeats_are_bounded(completed, simulated_probes, bad):  # noqa: F811
    root, store, run_id = completed
    with pytest.raises(ValueError, match="repeats"):
        verification.verify_factory(run_id, root=root, repeats=bad)


def test_agent_card_freshness_follows_the_measure_definition():
    url = "https://agent.example/.well-known/agent-card.json"
    body = json.dumps({"name": "a", "skills": [{"id": "review"}, {"id": "fix"}]}).encode()
    binding = card_binding(url, body, skill_ids=["review"])
    assert agent_card_fresh(binding, body) is True
    assert agent_card_fresh(binding, body + b" ") is False
    assert agent_card_fresh({**binding, "skill_ids": ["deploy"]}, body) is False
    assert agent_card_fresh(card_binding(url, b"[]"), b"[]") is False
    assert agent_card_fresh({"well_known_url": url}, body) is False
    record = {"subject": {"agent_card": binding}}
    assert agent_card_measure(record, body, url) == {
        "id": "interop.agent_card_fresh",
        "value": True,
    }
    assert agent_card_measure(record, b"{}", url)["value"] is False
    assert (
        agent_card_measure(record, body, "https://other.example/.well-known/agent-card.json")
        is None
    )
    assert agent_card_measure({"subject": {}}, body, url) is None
