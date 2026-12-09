"""Vendor CLI binary overrides, argument validation, job pool and session parsing."""

import asyncio
import stat

import pytest

from superqode.desktop_service.authentication import BUSY_MESSAGE, AuthenticationActions
from superqode.runtime import vendor_hub as vhub
from superqode.runtime.cli_binaries import agy_binary, grok_binary


def _fake_executable(path):
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


@pytest.mark.parametrize(
    ("resolver", "env_var", "default"),
    [(grok_binary, "SUPERQODE_GROK_BIN", "grok"), (agy_binary, "SUPERQODE_AGY_BIN", "agy")],
)
def test_binary_override_honors_explicit_path_off_path(
    tmp_path, monkeypatch, resolver, env_var, default
):
    exe = _fake_executable(tmp_path / f"custom-{default}")
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setenv(env_var, exe)
    assert resolver() == exe


@pytest.mark.parametrize(
    ("resolver", "env_var", "default"),
    [(grok_binary, "SUPERQODE_GROK_BIN", "grok"), (agy_binary, "SUPERQODE_AGY_BIN", "agy")],
)
def test_binary_override_never_falls_back(tmp_path, monkeypatch, resolver, env_var, default):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    _fake_executable(bindir / default)
    monkeypatch.setenv("PATH", str(bindir))
    monkeypatch.delenv(env_var, raising=False)
    assert resolver() == str(bindir / default)
    monkeypatch.setenv(env_var, str(tmp_path / "missing"))
    assert resolver() is None


def test_grok_action_uses_override(tmp_path, monkeypatch):
    exe = _fake_executable(tmp_path / "my-grok")
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setenv("SUPERQODE_GROK_BIN", exe)
    seen = []

    async def fake_cli_output(root, argv, **kwargs):
        seen.append(argv)
        return "ok"

    monkeypatch.setattr(vhub, "cli_output", fake_cli_output)
    asyncio.run(vhub.run_grok_action(tmp_path, "doctor", ""))
    assert seen[0][0] == exe


@pytest.mark.parametrize(
    "arg",
    [
        "--always-approve",
        "--always-approve=true",
        "--always-appr",
        "--dangerously-skip-permissions=1",
        "--dangerously-bypass",
        "--alw",
    ],
)
def test_validate_args_rejects_forbidden_flag_forms(arg):
    with pytest.raises(ValueError, match="does not invoke vendor CLIs"):
        vhub._validate_args(["list", arg])


@pytest.mark.parametrize(
    "args", [["--all"], ["--json"], ["--dry-run"], ["--al"], ["--dangerous-mode-off"]]
)
def test_validate_args_keeps_innocent_flags(args):
    assert vhub._validate_args(args) == args


@pytest.mark.parametrize(
    "args",
    [
        ["-c", "approval_policy=never"],
        ["--config", "sandbox_mode=danger-full-access"],
        ["--config=approval_policy=never"],
        ["-capproval_policy=never"],
    ],
)
def test_codex_config_overrides_are_rejected(args):
    with pytest.raises(ValueError, match="Codex config overrides"):
        vhub._validate_args(args, vendor="codex")


def test_codex_config_check_ignores_wrapped_command_and_other_vendors():
    args = ["docs", "--", "bash", "-c", "serve-docs"]
    assert vhub._validate_args(args, vendor="codex") == args
    assert vhub._validate_args(["-c", "x"], vendor="grok") == ["-c", "x"]
    assert vhub._validate_args(["--json"], vendor="codex") == ["--json"]


def test_run_codex_action_blocks_config_override(tmp_path, monkeypatch):
    monkeypatch.setattr("superqode.runtime.codex_cli.codex_binary", lambda: "/usr/bin/codex")

    async def unexpected(*args, **kwargs):
        raise AssertionError("codex must not run")

    monkeypatch.setattr(vhub, "cli_output", unexpected)
    with pytest.raises(ValueError, match="Codex config overrides"):
        asyncio.run(vhub.run_codex_action(tmp_path, "mcp", "list", ["-c", "x=y"]))


def test_antigravity_action_rejects_flag_forms(tmp_path, monkeypatch):
    from superqode.runtime import antigravity_hub

    monkeypatch.setattr(antigravity_hub, "_require_agy", lambda: "/usr/bin/agy")
    with pytest.raises(ValueError, match="dangerously-skip-permissions"):
        asyncio.run(
            antigravity_hub.run_antigravity_action(
                tmp_path, "mcp", "list", ["--dangerously-skip-permissions=true"]
            )
        )


def test_grok_sessions_parser_keeps_spaced_timestamps_together():
    # Defensive fixture: column values that contain a single space. This is
    # not captured grok output; it guards against date-time columns.
    raw = (
        "SESSION ID                            CREATED           UPDATED           SOURCE  SUMMARY\n"
        "01a21f17-faaa-7d50-acb6-528bbe49934b  2026-11-27 09:15  2026-11-28 18:02  local   ACPv2 plan\n"
    )
    rows = vhub.parse_grok_sessions_list(raw)
    assert rows == [
        {
            "id": "01a21f17-faaa-7d50-acb6-528bbe49934b",
            "created": "2026-11-27 09:15",
            "updated": "2026-11-28 18:02",
            "source": "local",
            "summary": "ACPv2 plan",
        }
    ]


def test_grok_sessions_parser_single_spaced_fallback():
    rows = vhub.parse_grok_sessions_list("01a21f17-faaa 2026-11-27 2026-11-28 local Fix bug\n")
    assert rows[0]["created"] == "2026-11-27"
    assert rows[0]["summary"] == "Fix bug"


def test_job_pool_busy_message_is_neutral():
    manager = AuthenticationActions()

    async def blocked(_status):
        await asyncio.sleep(30)

    ids = [manager.start(blocked)["id"] for _ in range(4)]
    try:
        with pytest.raises(ValueError) as excinfo:
            manager.start(blocked)
        assert str(excinfo.value) == BUSY_MESSAGE
        assert "sign-in" not in BUSY_MESSAGE
    finally:
        for identity in ids:
            manager.cancel(identity)


@pytest.fixture
def off_path_overrides(tmp_path, monkeypatch):
    """Grok and agy executables reachable only through the SuperQode overrides."""
    grok = _fake_executable(tmp_path / "my-grok")
    agy = _fake_executable(tmp_path / "my-agy")
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    monkeypatch.setenv("SUPERQODE_GROK_BIN", grok)
    monkeypatch.setenv("SUPERQODE_AGY_BIN", agy)
    return {"grok": grok, "agy": agy}


def test_subscription_binary_path_honors_grok_override(off_path_overrides):
    from superqode.providers.subscription_login import binary_path, get_login_spec

    assert binary_path(get_login_spec("grok")) == off_path_overrides["grok"]


def test_runtime_listing_sees_overridden_grok_and_agy(off_path_overrides):
    from superqode.runtime.registry import list_runtimes

    runtimes = {info.name: info for info in list_runtimes()}
    assert runtimes["grok-cli"].installed
    assert runtimes["antigravity-cli"].installed


def test_grok_model_probe_uses_override(tmp_path, monkeypatch, off_path_overrides):
    from superqode.desktop_service import connection_controls
    from superqode.desktop_service.connection_probe import probe_route

    seen = []

    async def fake_cli_output(root, argv, vendor=None, **kwargs):
        seen.append(argv)
        return ""

    monkeypatch.setattr(connection_controls, "cli_output", fake_cli_output)
    asyncio.run(probe_route(tmp_path, {"runtime": "grok-cli", "available": True}, lambda *_: None))
    assert seen and seen[0][0] == off_path_overrides["grok"]


@pytest.mark.parametrize(
    ("route", "key"),
    [
        ({"runtime": "grok-cli"}, "grok"),
        ({"runtime": "grok-cli", "subscription_vendor": "grok"}, "grok"),
        ({"agent_id": "grok"}, "grok"),
        ({"agent_id": "antigravity"}, "agy"),
        ({"runtime": "antigravity-cli"}, "agy"),
    ],
)
def test_cli_plan_honors_overrides(off_path_overrides, route, key):
    from superqode.desktop_service.connection_controls import cli_plan

    plan = cli_plan(route)
    assert plan is not None
    assert plan["argv"] == [off_path_overrides[key]]
