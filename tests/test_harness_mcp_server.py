"""Tests for exposing SuperQode harnesses over MCP."""

from pathlib import Path

import pytest

from superqode.mcp.harness_server import (
    _resolve_provider_model,
    build_harness_mcp_server,
    build_steps_from_spec,
    discover_harness_specs,
    run_server,
)

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "harnesses"


def test_discover_harness_specs_finds_examples():
    specs = discover_harness_specs(str(EXAMPLES))
    assert "coding" in specs
    assert specs["coding"].suffix in (".yaml", ".yml")


def test_discover_unknown_dir_is_empty():
    assert discover_harness_specs("/no/such/harness/dir") == {}


def test_server_registers_harness_tools():
    server = build_harness_mcp_server(str(EXAMPLES))
    import asyncio

    assert type(server).__module__.startswith("mcp.server.mcpserver")
    tools = asyncio.run(server.list_tools())
    names = {t.name for t in tools}
    assert {"list_harnesses", "describe_harness", "run_harness", "code_mode"} <= names


@pytest.mark.parametrize(
    ("transport", "expected"),
    [
        ("stdio", {"transport": "stdio"}),
        (
            "http",
            {"transport": "http", "host": "127.0.0.2", "port": 9876},
        ),
    ],
)
def test_run_server_passes_transport_settings_to_fastmcp(monkeypatch, transport, expected):
    calls = []

    class FakeServer:
        def run(self, **kwargs):
            calls.append(kwargs)

    monkeypatch.setattr(
        "superqode.mcp.harness_server.build_harness_mcp_server",
        lambda harness_dir: FakeServer(),
    )

    run_server(
        transport=transport,
        host="127.0.0.2",
        port=9876,
        harness_dir=str(EXAMPLES),
    )

    assert calls == [expected]


@pytest.mark.parametrize("spec_name", ["coding", "ds4"])
def test_build_steps_from_spec_produces_steps(spec_name):
    from superqode.harness import load_harness_spec

    spec = load_harness_spec(str(EXAMPLES / f"{spec_name}.yaml"))
    steps = build_steps_from_spec(spec, "add a healthcheck endpoint")
    assert len(steps) >= 1
    assert all(getattr(s, "id", None) for s in steps)


def test_resolve_provider_model_from_spec_primary():
    spec = type(
        "S",
        (),
        {"model_policy": type("MP", (), {"primary": "openai/gpt-4o"})()},
    )()
    provider, model = _resolve_provider_model(spec, "", "")
    assert provider == "openai"
    assert model == "gpt-4o"


def test_resolve_provider_model_explicit_overrides(monkeypatch):
    monkeypatch.delenv("SUPERQODE_MCP_PROVIDER", raising=False)
    monkeypatch.delenv("SUPERQODE_MCP_MODEL", raising=False)
    spec = type("S", (), {"model_policy": type("MP", (), {"primary": "openai/gpt-4o"})()})()
    provider, model = _resolve_provider_model(spec, "anthropic", "claude-haiku-4-5")
    assert provider == "anthropic"
    assert model == "claude-haiku-4-5"


@pytest.mark.asyncio
async def test_describe_harness_tool_returns_details():
    server = build_harness_mcp_server(str(EXAMPLES))
    result = await server.call_tool("describe_harness", {"harness": "coding"})
    content = result[0] if isinstance(result, tuple) else result.content
    text = content[0].text
    assert "Harness: coding" in text
    assert "Workflow mode:" in text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool, extra", [("describe_harness", {}), ("run_harness", {"task": "test"})]
)
async def test_unknown_harness_is_tool_error(tool, extra):
    from mcp import Client

    async with Client(build_harness_mcp_server(str(EXAMPLES))) as client:
        result = await client.call_tool(tool, {"harness": "does-not-exist", **extra})
    assert result.is_error
    assert "Unknown harness" in result.content[0].text
