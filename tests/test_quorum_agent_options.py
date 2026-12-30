"""Quorum CLI selection, VM preflight and pinned-package recovery."""

import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from superqode.desktop_service.quorum_service import QuorumDesktopService
from superqode.quorum import adapters, guest_maintenance, superagentos as guest
from superqode.quorum.workflow import default_workflow_config, workflow_config_from_dict

OPTIONS = {
    "grok": {"model": "grok-4.7-build-fast", "reasoning_effort": "low"},
    "codex": {"reasoning_effort": "medium"},
    "antigravity": {"reasoning_effort": "high"},
}


def test_desktop_options_round_trip(tmp_path):
    service = QuorumDesktopService(None)
    cfg = service._workflow_config(
        tmp_path, dict(reviewers=["grok", "antigravity"], timeout_s=600, agent_options=OPTIONS)
    )
    assert cfg.agent_options == OPTIONS
    assert all(stage.timeout_s == 600 for stage in cfg.stages)
    assert workflow_config_from_dict(cfg.to_dict()) == cfg
    assert "agent_options" not in default_workflow_config().to_dict()
    assert service._workflow_config(tmp_path, {"config": cfg.to_dict()}) == cfg


@pytest.mark.parametrize(
    "bad",
    [
        {"grok": {"model": "--tools"}},
        {"grok": {"model": "bad\nmodel"}},
        {"grok": {"reasoning_effort": "MAX"}},
        {"codex": {"args": ["-c"]}},
        {"local-ollama": {"model": "unknown"}},
        {"antigravity": {"reasoning_effort": 3}},
    ],
)
def test_cli_options_are_typed(bad):
    with pytest.raises(ValueError):
        default_workflow_config(agent_options=bad)


@pytest.mark.parametrize("write", [True, False])
@pytest.mark.parametrize(
    "seat,flags",
    [
        ("grok", ["--model", "grok-4.7-build-fast", "--reasoning-effort", "low"]),
        ("codex", ["-c", 'model_reasoning_effort="medium"']),
        ("antigravity", ["--effort", "high"]),
    ],
)
def test_local_calls_preserve_role_and_default_argv(monkeypatch, tmp_path, seat, flags, write):
    calls = []

    def fake(argv, **kwargs):
        calls.append(argv)
        return SimpleNamespace(stdout="OK", stderr="", returncode=0)

    monkeypatch.setattr(adapters.shutil, "which", lambda name: name)
    monkeypatch.setattr(adapters, "_run_cli_process", fake)
    invoke = adapters.invoke_native_cli_write if write else adapters.invoke_native_cli
    template = (adapters.WRITABLE_CLI_COMMANDS if write else adapters.NATIVE_CLI_COMMANDS)[seat]
    original = list(template)
    for options in [OPTIONS, {}]:
        assert (
            invoke(
                seat, "test input", tmp_path, require_verified_route=False, agent_options=options
            )
            == "OK"
        )
    assert original == template
    offset = 2 if seat == "codex" else 1
    assert calls[0] == calls[1][:offset] + flags + calls[1][offset:]
    assert calls[1][0] == template[0]
    if not write:
        assert ("read-only" if seat == "codex" else "plan") in calls[0]


def test_preflight_preview_does_not_mutate_or_claim_unverified_recovery(monkeypatch):
    actions = []
    verified = False

    def check(*args):
        return (
            verified,
            {
                "verified": verified,
                "status": "ok" if verified else "invalid-install",
                "source": "installed",
            },
            False,
        )

    def maintain(backend, machine, action, clients):
        nonlocal verified
        actions.append(action)
        if action == "restore":
            verified = True
        return {"versions": {"agy": "1.6.4"}, "recoverable": True, "retained": "agy-before"}

    monkeypatch.setattr(guest, "_ready_check", check)
    monkeypatch.setattr(guest, "_maintenance", maintain)
    monkeypatch.setattr(
        guest,
        "SuperagentOSBackend",
        lambda **kw: SimpleNamespace(
            transport="saos-vm", status=lambda name: {"network": "nat", "power": "running"}
        ),
    )
    args = (
        guest.SuperagentOSConfig(machine="sample", network_mode="nat"),
        ["antigravity"],
        set(),
        True,
    )
    _, routes, _ = guest.guest_routes(*args, allow_start=False)
    assert routes[0]["restore_on_start"] and not routes[0]["managed"]
    assert "restore" not in actions
    meta, routes, _ = guest.guest_routes(*args, repair=True)
    assert routes[0]["managed"] and not routes[0]["restore_on_start"]
    assert meta["retained_agy_package"] == "agy-before"
    assert actions.count("restore") == 1
    verified = False
    monkeypatch.setattr(
        guest, "_maintenance", lambda *args: (_ for _ in ()).throw(ValueError("Unknown package"))
    )
    _, routes, _ = guest.guest_routes(*args, repair=True)
    assert not routes[0]["available"] and "package check" in routes[0]["reason"]


def test_install_only_when_missing_and_verify_afterwards(monkeypatch):
    actions = []

    def execute(machine, argv, **kwargs):
        actions.append(argv)
        return {"exit_code": 0}

    monkeypatch.setattr(
        guest,
        "SuperagentOSBackend",
        lambda **kw: SimpleNamespace(
            status=lambda mid: {"network": "nat", "power": "running"}, exec=execute
        ),
    )

    def check(*args):
        if actions:
            return True, {"status": "ok", "verified": True, "source": "installed"}, False
        return False, {"status": "missing"}, False

    monkeypatch.setattr(guest, "_ready_check", check)
    assert guest.install_missing_agent("machine", "antigravity")["installed"]
    assert actions == [["saos", "agent", "install", "agy", "--apply"]]
    with pytest.raises(ValueError):
        guest.install_missing_agent("machine", "antigravity")
    assert len(actions) == 1
    with pytest.raises(ValueError, match="Confirm"):
        QuorumDesktopService(None).handle("superagentos.install_missing", {})


def test_incompatible_vm_flags_stop_before_prompt():
    commands = []

    def execute(machine, argv, **kwargs):
        commands.append(argv)
        return {"exit_code": 0, "stdout": "--model", "stderr": ""}

    with pytest.raises(ValueError, match="--reasoning-effort"):
        guest._check_cli_options(SimpleNamespace(exec=execute), "vm", "grok", OPTIONS["grok"])
    assert commands == [["saos", "agent", "run", "grok", "--", "--help"]]


def test_maintenance_stays_local_to_quorum_launcher():
    cmd = ["saos", "agent", "run", "agy", "--", "--version"]
    assert guest._agy_command(cmd, False) == ["env", "SSH_TTY=vsock", *cmd]
    managed = guest._agy_command(cmd, True)
    assert managed[-len(cmd) :] == cmd
    assert 'env["AGY_CLI_DISABLE_AUTO_UPDATE"] = "true"' in managed[6]
    result = {
        "stdout": json.dumps({"error": "agy installation differs from the lock"}),
        "stderr": "",
    }
    assert "managed installation" in guest._guest_failure(result, "antigravity")
    assert "private" not in guest._guest_failure({"stdout": '{"error":"private"}'}, "grok")


@pytest.fixture
def package(tmp_path):
    root = tmp_path / "tools"
    slot = root / "agy-test"
    target = slot / "bin/agy"
    target.parent.mkdir(parents=True)
    link = tmp_path / "agy"
    link.symlink_to(target)
    target.write_bytes(b"vendor package")
    target.chmod(0o700)

    def digest(directory: Path):
        result = hashlib.sha256()
        for name in ("bin/agy", "bin"):
            path = directory / name
            sha = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
            result.update(json.dumps([name, path.stat().st_mode, sha]).encode() + b"\n")
        return result.hexdigest()

    proof = dict(lock="catalog", tree_sha256=digest(slot))
    (slot / "installed.json").write_text(json.dumps(proof))
    target.rename(target.with_name("agy.123.old"))
    target.write_bytes(b"self update")
    installer = SimpleNamespace(
        entry=lambda name: link,
        repository=lambda: root,
        fingerprint=lambda spec: spec,
        tree_digest=digest,
        sync_payload=lambda fd: None,
        state=SimpleNamespace(flush_directory=lambda path: None),
        plan=lambda *args: {
            "verified": digest(link.resolve().parent.parent) == proof["tree_sha256"]
        },
    )
    return installer, link, target


def test_recovery_keeps_updated_package(package):
    installer, link, target = package
    assert guest_maintenance.restore(installer, {"agy": "catalog"}) == "agy-test"
    assert link.read_bytes() == b"vendor package"
    assert target.read_bytes() == b"self update"
    assert target.with_name("agy.123.old").is_file()


@pytest.mark.parametrize("problem", ["bad_bytes", "extra", "symlink", "lock", "recheck"])
def test_recovery_refuses_ambiguous_or_failed_install(package, problem):
    installer, link, target = package
    old = target.with_name("agy.123.old")
    if problem == "bad_bytes":
        old.write_bytes(b"different")
    if problem == "extra":
        target.with_name("agy.456.old").touch()
    if problem == "symlink":
        old.unlink()
        old.symlink_to(target)
    if problem == "recheck":
        installer.plan = lambda *args: {"verified": False}
    with pytest.raises(ValueError):
        guest_maintenance.restore(installer, {"agy": "changed" if problem == "lock" else "catalog"})
    assert os.readlink(link) == str(target)
    assert target.read_bytes() == b"self update"
