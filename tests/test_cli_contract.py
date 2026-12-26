"""Regression contract for the public Click command tree."""

from __future__ import annotations

import hashlib
from contextlib import ExitStack
from pathlib import PurePath
from unittest import mock

import click

from superqode.main import cli_main


EXPECTED_COMMAND_COUNT = 551
# Rebaselined for `superqode update` (261 -> 262: exactly one command added),
# and again for the `copilot-cli` / `grok-cli` subscription runtimes, which
# widen the --runtime choice list without adding a Click command. The same work
# dropped `gemini-cli` from --connect, because it is an API-key route and a
# subscription entry must never put the user on metered API billing; the agent
# stays reachable via `:connect acp gemini`.
#
# Rebaselined again for the `:connect` ownership ladder. `--connect` derives its
# choices from the profile registry, so the new `agents` / `models` / `build`
# root and the four `build-*` routes widen the choice list, and the help text
# now names those rungs instead of the old five-option screen. No Click command
# was added or removed, so the count is unchanged.
# Rebaselined for `superqode serve a2a`, which adds one Click command and its
# A2A 1.0, storage, authentication, and Agent Card export options.
# Rebaselined for the PiPy harness, which adds `harness-pipy` to the
# `--connect` choice list in second position, after `harness-core`.
# `--connect` derives its choices from the profile registry, so no Click
# command was added and the count is unchanged.
# Rebaselined for the Muse Code subscription profile, which adds `muse` to the
# `--connect` choice list after `antigravity`. Same registry-derived mechanism,
# so no Click command was added and the count is unchanged.
# Rebaselined for the Prime Agent subscription profile, which adds `prime-agent`
# to the `--connect` choice list after `muse`. Same registry-derived mechanism,
# so no Click command was added and the count is unchanged.
# Rebaselined for the native RLM harness, which adds `harness-rlm` to the
# `--connect` choice list after `harness-core`. No Click command was added.
# Rebaselined for the DeepSeek Harness preset, which adds `deepseek-harness` to
# the `harness init --template` choice list. No Click command was added.
# Rebaselined for the public Harness Hub: `hub`, `hub list`, and `hub show`
# expose the same versioned catalog used by the TUI and publication builds.
# Rebaselined for `hub --readiness`, whose choices now cover every published
# state (`supported` and `not-supported` were unreachable, `discover` matched
# nothing). Only the choice list changed, so no Click command was added.
# Rebaselined again after the Hub narrowed to harnesses only: model-access and
# inference routes left the catalog, so `supported` became unreachable and was
# dropped from the choice list. Still no Click command added.
# Rebaselined for `harness drift`, which compares a spec's declarations against
# what actually resolves. One Click command added, so the count moves to 267.
# Rebaselined for first-party DeepAgents support and the Hub openness filter:
# `deepagents` joins the `harness init --template` choices, `deepagents-code`
# joins the registry-derived `--connect` choices, and `hub` gains `--openness`.
# All three widen existing option lists, so the count stays at 267.
# Rebaselined for Factory Droid's Closed key path: `droid-key` joins the
# registry-derived `--connect` choices. No Click command was added.
# Rebaselined for Junie, Letta, Warp, and the rest of the Open/Closed catalog
# ids on the registry-derived `--connect` choice list. No Click command added.
# Rebaselined for fx Subscriptions (`fx`) and the Open Gateway-key row
# (`fx-key`) on the registry-derived `--connect` choice list. No Click
# command was added.
# Rebaselined for the connect IA default moving to v2: the registry-derived
# `--connect` choices now draw `agent-open-harnesses` and
# `agent-closed-harnesses` where v1 drew `other-harnesses`. The legacy id
# still resolves, so this swaps entries rather than adding a command.
# Rebaselined for `superqode connect uhp` (267 -> 268: exactly one command
# added), which connects a Unified Harness Protocol server and lists the
# harnesses it advertises. The profile is reachable by id and does not draw a
# row in the agents menu, so the `--connect` choice list is unchanged. The
# `connect` group help also now names UHP alongside ACP, BYOK, and local.
# Rebaselined for the Protocols screen, the fourth root choice. `--connect`
# derives its choices from the profile registry, so the `protocols`,
# `protocol-acp`, `protocol-a2a`, and `protocol-uhp` rows widen the choice
# list. No Click command was added, so the count is unchanged.
# Rebaselined for `connect uhp --max-output-tokens`, one new option on an
# existing command, so the count is again unchanged.
# Rebaselined for the `a2a-keys` group and its `secret`, `issue`, `verify`, and
# `status` subcommands, which issue and revoke API keys for a hosted A2A agent
# (268 -> 273: five commands added). The same work added
# `serve a2a --no-task-store`, one new option that keeps A2A task records in
# memory where the filesystem does not survive a deploy.
# Rebaselined for `superqode connect a2a` (273 -> 274: one command added),
# which fetches an Agent Card and can send one message on the first binding
# the client can speak.
# Rebaselined for `connect a2a --inspect`, one new option on that command, so
# the count is unchanged.
# Rebaselined for `connect a2a --conformance`, one new option on that command,
# so the count is unchanged.
# Rebaselined for `connect a2a --header` and `--no-send`, two new options on
# that command, so the count is unchanged.
# Rebaselined for `connect a2a --oauth/--no-oauth`, flags on that command, so
# the count is unchanged.
# Rebaselined for `connect a2a --logout`, one new option on that command, so
# the count is unchanged.
# Rebaselined for `connect a2a --tls-cert` and `--tls-key`, two new options
# on that command, so the count is unchanged.
# Rebaselined for Grok Build moving up the registry-derived `--connect` choice
# list, where it now follows `codex` directly instead of sitting after
# `prime-agent`. Order comes from the profile registry, so this reorders the
# rendered choice list without adding a Click command; the count is unchanged.
# Rebaselined for `serve a2a --anonymous-per-minute`, `--keyed-per-minute` and
# `--global-per-day`, which expose rate ceilings that were previously only
# reachable by editing the dataclass. That made the A2A TCK impossible to run:
# its several hundred requests were throttled by the 10/minute anonymous
# default. Three new options on an existing command, so the count is unchanged.
# Rebaselined again to remove `--conformance-mode`. Answering the TCK means
# changing behaviour according to a client-supplied message id, which a
# published agent must never do, and a flag is one misconfiguration away from
# doing it in production. The fixtures moved to scripts/a2a_tck_sut.py, outside
# the installed package. One option removed, count still unchanged.
# Rebaselined for `sq gauge`, which emits and checks Agent Quality Records.
# One new group and four subcommands (run, gate, show, verify), so the count
# moves 274 -> 279 and no existing command changed.
# Rebaselined for `hub --language`, which filters the catalogue by the language
# a harness is implemented in. One new option on `hub` and `hub list`, and the
# rendered `hub` help now lists the language choices, so the digest moves. No
# Click command was added or removed and the count is unchanged.
# Rebaselined for `superqode serve uhp`, which adds one Click command for a
# native UHP Core bind of one SuperQode HarnessSpec (279 -> 280).
# Rebaselined for `connect a2a --allow-origin` and `--jws-trust-root`, plus
# inspect help naming card-review findings. Two new options on an existing
# command, so the count is unchanged.
# Rebaselined for 2.4.0 Jev integration help: labelled `harness eval` flags,
# rubric-grader env, and related help wording. No Click command was added or
# removed, so the count is unchanged.
# Rebaselined for the cross-harness optimizer and the accumulated local gateway
# command surface in this release (`optimize doctor/env/run` and
# `serve optimize`), moving the rendered tree from 280 to 287 commands. The
# labeled `optimize bench` command adds one more command (287 -> 288).
# Rebaselined for the reusable Jev Tool Routing service: `optimize mcp` exposes
# the local stdio transport and `serve jev` exposes authenticated HTTP +
# Streamable HTTP MCP (288 -> 290).
# The developer-preview `optimize setup` and `optimize verify` readiness
# commands complete the local shipping surface (290 -> 292).
# Native Gemini gateway support adds `x-goog-api-key` to the existing
# `serve optimize --upstream-key-header` choice without adding a command.
# Managed launcher lifecycle adds enable, status, disable, uninstall, and the
# hidden shim target `launch` (292 -> 297).
# The open-source Exo setup row adds one registry-derived `--connect` choice.
# Click renders those choices as commands in this contract traversal, moving
# the count 297 -> 298 without adding a new implementation entry point.
# RLM Code is now a selectable optional harness, which widens the generated
# harness choice lists without adding another Click command.
# Rebaselined for Gemini subscription discovery and explicit model/account
# alternatives. Only the registry-derived --connect choices change.
# Gauge gate adds --require-ship to enforce recorded approval and L2 readiness.
# No command is added or removed.
# Rebaselined for interactive resume/fork and startup approval/interaction options.
# Rebaselined for the command surface shipped after 2.4.38: `mcp list`,
# `mcp login`, `mcp logout`, `mcp reconnect`, `work programs`,
# `work program-run`, `work invocations`, `work reconcile`, and
# `benchmark compare` (298 -> 307). The same releases added
# `harness eval --recovery-store` and refreshed the registry-derived
# `--connect` choice list. No previously shipped command was removed.
# The 2.10.1 surface includes SystemOne Tune and the commands added since
# 2.4.44. This audit changes no Click commands or CLI options.
# Theme management adds one group and four commands; startup adds --theme/--use-theme.
# The offline theme gallery adds browse and install, and refreshes group help.
# Rebaselined for JSONL, project continuation, debug logging, configured model
# defaults and the readable --connect SOURCE metavar. Lazy commands are visited
# through Click's public list/get API in canonical order; all 319 routes remain.
# --approval-mode now documents supported headless runtimes as well as the TUI.
# Rebaselined for theme compatibility and native/Pi JSON export (319 -> 321).
# Benchmark comparison adds --dry-run and --artifacts without changing commands.
# `harness init --template` choices are now derived from the template registry,
# so codegem and the other registered templates join the choice list. Only the
# choice list widens; no Click command is added or removed.
# Harness2 adds the refine group and inspect, resume, cancel, and apply commands
# (321 -> 326). Both Click renderers were verified against the new help tree.
# Strands adds its setup group and setup/doctor commands (326 -> 329),
# plus the governed ACP harness options and registry-derived choices.
# Local evaluation adds only `local eval` and `local promote` (329 -> 331).
# Removing those two registrations reproduces both prior renderer digests.
# Apple's native bridge adds Python/Swift to the two Hub --language filters.
# Both Click renders were diffed against 448e4153: only those two choice lists
# changed. Command count stays 331; both old digests were reproduced first.
# Connection setup clarifies existing credentials, ACP, and API keys in the
# root and connect help pages. Both renderers still expose 331 routes.
# SystemOne adds decision, decision-providers and serve decisions (331 -> 334).
# Help fixtures were regenerated without invoking callbacks or running tests.
# Silicon adds one choice to `harness init --template`. Both renders still
# expose 334 routes, and only that choice list changed.
# Software Factory adds 71 routes, all under `superqode factory` (334 -> 405):
# definition, trial, worker, verify, evidence, verifier, intake (including
# schedule tick), operations, improve, campaign, suite, release and authoring
# commands. No route outside `factory` changed. Both digests were regenerated
# with Click 8.1.8 and 8.5.1, after confirming each reproduces the previous
# 334-route baseline at 88d3f844.
# `factory workflows` adds one route (405 -> 406). Both renders were
# regenerated for that command. No route outside `factory` changed.
# Root options add `--effort` and clarify `--harness` default for Gemini/Gemma.
# Adding `triage-spec-build` to `TEMPLATE_NAMES` widens factory workflow choices;
# command count stays 406.
# Factory model setup/start (+2), historical benchmarks (+4), demo (+3),
# local drafts (+3), evidence summary (+1) and Pydantic Coder (+5) add the
# intended eighteen routes (406 -> 424). Existing commands remain available.
# ACP v2 Preview adds `acp` and `acp doctor` (+2 routes: 424 -> 426) plus
# `--protocol-version` on `agents doctor` and `serve acp`. Both Click 8.1.8
# and Click 8.5.1 digests were regenerated for this tree.
# Terminal parity adds `acp protocol` and explicit --protocol policy options.
# Both Click renders below were regenerated and inspected.
# The Codex passthrough adds one route. Codex owns the forwarded help at runtime.
# Rebaselined for `superqode websearch` and its status, use, key, and test
# subcommands (428 -> 433: five help pages added). Both Click 8.1.8 and
# Click 8.5.1 digests were regenerated for this tree.
# Rebaselined for Z.AI `--region` help on `auth login` and `zai` choices on
# `websearch` (command count stays 433). Both Click 8.1.8 and Click 8.5.1
# digests were regenerated for this tree.
# Rebaselined after removing tuned model-family harness presets from
# `BUILTIN_TEMPLATES` (command count stays 433). Both Click 8.1.8 and
# Click 8.5.1 digests were regenerated for this tree.
# Rebaselined for Software Factory workflow builder, delivery, inbox,
# economics, monitor, learn, multi-repo discovery, studio, and bench routes
# (433 -> 454: 21 new factory subcommands). Regenerated with Click 8.1.8.
# Rebaselined after aligning lazy command help summaries for `optimize` and
# `websearch` with their loaded Click commands so root help is identical before
# and after lazy command loading (command count stays 454). Click 8.1.8.
# The A2A server help includes --no-understand and --max-request-bytes.
# Rebaselined for the `sq factory traces` group (454 -> 470: 16 new help pages,
# including `rollout queue --task`). Regenerated with Click 8.1.8 and 8.5.1.
# The harness observability export adds --otlp-json. The command count is unchanged.
# Rebaselined for `superqode trace` (SuperTrace local-first MCP observability:
# 470 -> 480: 10 new help pages for trace + ui/wrap/proxy/mcp/search/mcp-server/import/export/clear).
# Regenerated with Click 8.1.8 and Click 8.5.1.
# Rebaselined for 11 subscription-only native CLI adapters (480 -> 491).
# Regenerated with Click 8.5.1.
# Factory work origin adds options to `factory trial` and `factory compile`.
# The SuperGauge extension adds `serve a2a --supergauge-extension`.
# Both Click renderers still expose 491 commands.
# Rebaselined for signed SuperGauge records: factory release-record (491 -> 492), gauge gate --verify-signature, and factory verify --repeats (opt-in default 1).
# ATIF v2 adds harness atif-recover and the run flags --atif-v2 and --atif-messages.
# 493 -> 551 adds Quorum workflow and review commands (19), Project Desk (30),
# local setup and checks (3), and Superagent (6). All prior paths are retained.
# Rendered with Click 8.3.1 and verified against both 8.4.2 and 8.5.1.
# The independent certificate adds --acceptance to gauge gate. Verified with Click 8.3.1 and 8.5.1.
EXPECTED_HELP_TREE_SHA256 = "91ff4bc2e96be79d2dabac289bf99636e7c7e484f7653430d9078f1710348fd2"
# Click 8.4.2 and 8.5 render optional group commands as [COMMAND] and case-insensitive
# choices in lower case. Both verified renders expose the same command tree.
EXPECTED_MODERN_CLICK_HELP_TREE_SHA256 = (
    "5c34f1e82fdc20a533df04f84ac3c97d88305f7bc15f9708a2a43d9bfcef939f"
)


def _render_help_tree() -> tuple[int, str]:
    """Render every help page in Click registration order without invoking callbacks."""
    blocks: list[str] = []

    def visit(command: click.Command, context: click.Context, path: tuple[str, ...]) -> None:
        # Path defaults legitimately use backslashes on Windows. Canonicalize
        # only those defaults, leaving help prose and escapes under contract.
        with ExitStack() as stack:
            for parameter in command.params:
                if isinstance(parameter.default, PurePath):
                    stack.enter_context(
                        mock.patch.object(parameter, "default", parameter.default.as_posix())
                    )
            blocks.append(f"$ {' '.join((*path, '--help'))}\n{command.get_help(context)}")
        if not isinstance(command, click.Group):
            return
        for name in command.list_commands(context):
            child = command.get_command(context, name)
            assert child is not None
            child_context = click.Context(child, info_name=name, parent=context)
            visit(child, child_context, (*path, name))

    root_context = click.Context(cli_main, info_name="superqode", terminal_width=78)
    visit(cli_main, root_context, ("superqode",))
    payload = "\n".join(blocks).encode()
    return len(blocks), hashlib.sha256(payload).hexdigest()


def test_cli_help_tree_matches_refactor_baseline():
    """Commands and help must match one of the verified Click renders."""
    command_count, help_digest = _render_help_tree()

    assert command_count == EXPECTED_COMMAND_COUNT
    assert help_digest in {EXPECTED_HELP_TREE_SHA256, EXPECTED_MODERN_CLICK_HELP_TREE_SHA256}


def test_cli_help_tree_is_stable_after_lazy_command_loading():
    """Lazy command loading must not mutate rendered CLI help output."""
    first = _render_help_tree()
    second = _render_help_tree()

    assert first == second


def test_project_writer_lease_excludes_concurrent_cli_runs(tmp_path):
    import pytest

    from superqode.desktop_service.ownership import Lease

    path = tmp_path / "writer.lock"
    owner = Lease(path)
    try:
        owner.record(pid=123)
        with pytest.raises(ValueError, match="owns this workspace"):
            Lease(path)
    finally:
        owner.close()
    Lease(path).close()


def test_codex_passthrough_preserves_arguments_and_exit_code(monkeypatch):
    from types import SimpleNamespace

    from click.testing import CliRunner
    from superqode.commands import codex as codex_command

    binary = "/fixture/codex"
    arguments = ["sandbox", "macos", "--", "tool", "--mode=json", "--help", "", "a b", "$HOME"]
    monkeypatch.setattr("superqode.runtime.codex_cli.codex_binary", lambda: binary)

    def execv(executable, argv):
        assert executable == binary
        assert argv == [binary, *arguments]
        raise SystemExit(23)

    monkeypatch.setattr(codex_command, "os", SimpleNamespace(name="posix", execv=execv))
    result = CliRunner().invoke(cli_main, ["codex", *arguments])
    assert result.exit_code == 23
    assert not result.output


class TestHeadlessStdinNeverBlocks:
    def test_redirected_file_input_is_still_read(self, tmp_path):
        from superqode.main import _stdin_has_input

        path = tmp_path / "prompt.txt"
        path.write_text("piped project context", encoding="utf-8")
        with path.open(encoding="utf-8") as handle:
            with mock.patch("superqode.main.sys.stdin", handle):
                assert _stdin_has_input() is True
                assert handle.read() == "piped project context"

    """`superqode -p` must not hang on an inherited stdin that never sends EOF."""

    def test_idle_pipe_is_not_treated_as_input(self):
        """An open pipe with no data must not be read (this caused the hang)."""
        import os

        from superqode.main import _stdin_has_input

        read_fd, write_fd = os.pipe()
        try:
            with os.fdopen(read_fd, "r") as handle:
                with mock.patch("superqode.main.sys.stdin", handle):
                    assert _stdin_has_input() is False
        finally:
            os.close(write_fd)

    def test_pipe_with_data_is_still_read(self):
        """Real piped input (`cat f | superqode -p ...`) must keep working."""
        import os

        from superqode.main import _stdin_has_input

        read_fd, write_fd = os.pipe()
        os.write(write_fd, b"piped prompt\n")
        os.close(write_fd)
        try:
            with os.fdopen(read_fd, "r") as handle:
                with mock.patch("superqode.main.sys.stdin", handle):
                    assert _stdin_has_input() is True
        finally:
            pass
