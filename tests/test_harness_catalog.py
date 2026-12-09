import pytest

from superqode.harness import (
    DEFAULT_HARNESS_ID,
    get_model_family_route,
    list_harnesses,
    optional_harnesses,
    recommended_harnesses,
    resolve_harness,
)


def test_catalogue_has_core_default_and_preserved_workbench(tmp_path):
    entries = {entry.id: entry for entry in list_harnesses(tmp_path)}

    assert DEFAULT_HARNESS_ID == "core"
    assert next(iter(entries)) == "core"
    assert list(entries)[:7] == [
        "core",
        "rlm",
        "pipy",
        "workbench",
        "codegem",
        "systemone",
        "no-tool",
    ], "New configurations must preserve established native keyboard positions"
    assert entries["core"].default is True
    assert entries["core"].tools == ("read", "write", "edit", "bash")
    assert entries["core"].to_dict()["recommended_start"] is False
    assert entries["workbench"].default is False
    assert entries["workbench"].to_dict()["recommended_start"] is True
    assert "Web search and MCP are enabled" in entries["workbench"].description
    assert entries["systemone"].to_dict()["recommended_start"] is False
    assert entries["pipy"].to_dict()["recommended_start"] is False
    assert "patch" in entries["workbench"].tools
    assert len(entries["workbench"].tools) > len(entries["core"].tools)


def test_catalogue_resolves_compatibility_aliases(tmp_path):
    assert resolve_harness("minimal", root=tmp_path).id == "core"
    assert resolve_harness("native", root=tmp_path).id == "workbench"
    assert resolve_harness("coding", root=tmp_path).id == "workbench"


def test_catalogue_exposes_templates_as_directly_runnable_harnesses(tmp_path):
    entries = {entry.id: entry for entry in list_harnesses(tmp_path)}

    assert entries["benchmark-coding"].source == "built-in-template"
    assert entries["benchmark-coding"].category == "specialized"
    for removed in ("kimi-coding", "kimi-k3-coding", "qwen-coding", "gemma4-coding"):
        assert removed not in entries


def test_recommended_catalogue_hides_specialized_templates(tmp_path):
    complete = {entry.id: entry for entry in list_harnesses(tmp_path)}
    recommended = {entry.id: entry for entry in recommended_harnesses(tmp_path)}

    assert complete["core"].catalog_tier == "recommended"
    assert complete["workbench"].catalog_tier == "recommended"
    assert complete["benchmark-coding"].catalog_tier == "specialized"
    assert {"core", "workbench", "no-tool"} <= recommended.keys()
    assert "benchmark-coding" not in recommended

    # Visibility never changes direct resolution for specialized templates.
    assert resolve_harness("benchmark-coding", root=tmp_path).id == "benchmark-coding"


def test_optional_catalogue_contains_tau_without_main_or_acp_harnesses(tmp_path):
    optional = {entry.id: entry for entry in optional_harnesses(tmp_path)}

    assert list(optional) == [
        "rlm-code",
        "tau",
        "uhp",
        "deepseek-harness",
        "deepagents",
        "strands",
    ]
    assert optional["rlm-code"].source == "optional:rlm-code"
    assert optional["tau"].source == "optional:tau"
    assert optional["uhp"].source == "optional:uhp"
    assert optional["deepseek-harness"].source == "optional:deepseek-harness"
    assert optional["deepagents"].source == "optional:deepagents"
    assert "core" not in optional
    assert "copilot" not in optional


def test_kimi_family_route_stays_available(tmp_path):
    route = get_model_family_route("kimi")

    assert route.target() == "moonshot/kimi-k3"
    assert route.target("fast") == "moonshot/kimi-k2.7-code-highspeed"


def test_unknown_harness_suggests_close_catalogue_match(tmp_path):
    with pytest.raises(ValueError, match="Did you mean.*workbench"):
        resolve_harness("workbnch", root=tmp_path)


def test_deepagents_resolves_by_id_and_alias_without_the_package_installed(tmp_path):
    """A missing optional dependency is a setup hint, never a resolution error.

    The entry has to stay browsable so the Hub can tell the user how to get it.
    """
    entry = resolve_harness("deepagents", root=tmp_path)

    assert entry.id == "deepagents"
    assert entry.runtime == "deepagents"
    assert entry.source == "optional:deepagents"
    assert resolve_harness("deep-agents", root=tmp_path).id == "deepagents"
    assert resolve_harness("langchain-deepagents", root=tmp_path).id == "deepagents"
    if not entry.available:
        assert entry.issue
