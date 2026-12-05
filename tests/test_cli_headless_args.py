"""Root options may follow the headless prompt, and subcommands stay untouched."""

from __future__ import annotations

import pytest

from superqode.main import cli_main

FLAGS = [
    "--provider",
    "doubleword",
    "--model",
    "Amazon-FMR/Ergo",
    "--approval-mode",
    "auto",
    "--effort",
    "none",
    "--changes",
    "none",
    "--mode",
    "json",
]
PROMPT = "Reply with exactly: ergo ok"


def _context(argv):
    ctx = cli_main.make_context("superqode", list(argv))
    return ctx


def _headless_view(argv):
    ctx = _context(argv)
    messages = ctx.params.get("_headless_messages")
    if messages is None:
        # Click hands the prompt to resolve_command, which fills the messages.
        args = [*ctx.protected_args, *ctx.args]
        name, command, rest = cli_main.resolve_command(ctx, args)
        assert name == "__headless__"
        messages = ctx.params["_headless_messages"]
    return ctx.params, tuple(messages)


@pytest.mark.parametrize(
    "argv",
    [
        ["-p", PROMPT, *FLAGS],
        [*FLAGS, "-p", PROMPT],
        ["-p", *FLAGS, PROMPT],
        ["--print", PROMPT, *FLAGS],
        ["-p", PROMPT, "--provider=doubleword", "--model=Amazon-FMR/Ergo", "--effort=none"],
    ],
)
def test_root_options_are_read_in_every_position(argv):
    params, messages = _headless_view(argv)
    assert params["print_mode"] is True
    assert params["provider"] == "doubleword"
    assert params["model_name"] == "Amazon-FMR/Ergo"
    assert params["reasoning_effort"] == "none"
    assert messages == (PROMPT,)
    assert not any(part.startswith("--") for part in messages)


def test_flags_after_prompt_cover_the_remaining_root_options():
    argv = ["-p", PROMPT, *FLAGS, "--harness", "core", "--sandbox", "read-only", "-q", "--plan"]
    params, messages = _headless_view(argv)
    assert params["approval_mode"] == "auto"
    assert params["changes"] == "none"
    assert params["output_mode"] == "json"
    assert params["harness_path"] == "core"
    assert params["sandbox_backend"] == "read-only"
    assert params["quiet_logs"] is True
    assert params["plan_only"] is True
    assert messages == (PROMPT,)


def test_unquoted_multi_word_prompt_keeps_its_words():
    params, messages = _headless_view(["-p", "summarize", "this", "repo", "--provider", "ollama"])
    assert params["provider"] == "ollama"
    assert messages == ("summarize", "this", "repo")


def test_double_dash_keeps_the_rest_verbatim():
    argv = ["-p", "task", "--provider", "ollama", "--", "--model", "x"]
    assert cli_main._headless_args(argv) == [
        "-p",
        "--provider",
        "ollama",
        "task",
        "--",
        "--model",
        "x",
    ]


@pytest.mark.parametrize(
    "argv",
    [
        ["connect", "byok", "doubleword", "Amazon-FMR/Ergo"],
        ["providers", "models", "doubleword", "--json"],
        ["providers", "models", "doubleword", "--mode", "json"],
        ["-p", "providers", "models", "doubleword"],
        [],
        ["--provider", "doubleword"],
    ],
)
def test_subcommands_and_bare_invocation_are_not_reordered(argv):
    assert cli_main._headless_args(list(argv)) == argv


def test_prompt_without_headless_flag_is_not_reordered():
    argv = ["fix the bug", "--provider", "doubleword"]
    assert cli_main._headless_args(list(argv)) == argv


def test_help_is_left_alone():
    argv = ["-p", "task", "--help"]
    assert cli_main._headless_args(list(argv)) == argv
