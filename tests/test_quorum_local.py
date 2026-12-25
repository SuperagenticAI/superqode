"""Offline tests for the opt-in review route and terminal entry points."""

import json

import pytest
from click.testing import CliRunner

from superqode.commands.quorum import quorum
from superqode.quorum import local_reviewer
from superqode.quorum.adapters import invoke_native_cli
from superqode.quorum.workflow import (
    default_workflow_config,
    workflow_preflight,
    workflow_config_from_dict,
)
from test_quorum_workflow import _init_repo, _ballot
from test_desktop_service import desktop  # noqa: F401


def test_local_reviewer_is_qualified_read_only_and_pinned(tmp_path, monkeypatch):
    monkeypatch.setenv("SUPERQODE_STATE_ROOT", str(tmp_path))
    model = "sample:1b"
    model_info = dict(name=model, digest="a" * 64)
    prompts = []

    def respond(method, body=None, timeout=None):
        if method == "tags":
            return {"models": [model_info]}
        if method == "show":
            return {"capabilities": ["completion"]}
        assert method == "generate" and "tools" not in body
        prompts.append(body["prompt"])
        return dict(
            done=True,
            response=_ballot(
                "REQUEST_CHANGES",
                [
                    dict(
                        severity="high",
                        location="app.py:1",
                        rationale="subtraction instead of addition",
                    )
                ],
            ),
        )

    monkeypatch.setattr(local_reviewer, "_api", respond)
    qualification = local_reviewer.qualify(model)
    assert qualification["elapsed_ms"] >= 0
    member = qualification["id"]
    assert "app.py" in prompts[0]
    config = default_workflow_config(reviewers=[member])
    assert all(member not in s.participants and member in s.reviewers for s in config.stages)
    assert workflow_config_from_dict(config.to_dict()).to_dict() == config.to_dict()
    assert workflow_preflight(tmp_path, config)["minimum_calls"] == 6
    with pytest.raises(ValueError, match="only be a reviewer"):
        default_workflow_config(builder=member)
    assert "REQUEST_CHANGES" in invoke_native_cli(member, "review", tmp_path)
    model_info["digest"] = "b" * 64
    preview = workflow_preflight(tmp_path, config)
    stale = next(r for r in preview["routes"] if r["id"] == member)
    assert stale["destination"] == "Ollama on this machine" and not stale["available"]
    assert "changed" in stale["reason"]
    with pytest.raises(ValueError, match="changed"):
        invoke_native_cli(member, "private question", tmp_path)
    assert len(prompts) == 2
    model_info["remote_host"] = "example"
    with pytest.raises(ValueError, match="local weights"):
        local_reviewer.qualify(model)
    assert local_reviewer.qualified() is None
    assert len(prompts) == 2


def test_cli_preview_and_strict_without_provider_calls(tmp_path, monkeypatch):
    root = _init_repo(tmp_path / "repository")
    monkeypatch.chdir(root)
    runner = CliRunner()
    result = runner.invoke(
        quorum, ["workflow", "init", "--reviewers", "antigravity,grok,claude", "--include-release"]
    )
    assert result.exit_code == 0, result.output
    result = runner.invoke(quorum, ["workflow", "preview", "--json"])
    assert result.exit_code == 2, result.output
    data = json.loads(result.output)
    assert data["minimum_calls"] == 28 and not data["budget_sufficient"]
    assert len(data["routes"]) == 4
    runner.invoke(quorum, ["workflow", "init", "--force"])
    result = runner.invoke(quorum, ["workflow", "run", "--strict", "--task", "test"])
    assert result.exit_code != 0 and "Strict mode" in result.output


@pytest.mark.parametrize("name", ["core", "workbench", "pipy", "rlm"])
def test_studio_can_open_featured_presets(desktop, name):
    service, project, _ = desktop
    result = service.dispatch("studio.open", {"project": project["id"], "reference": name})
    assert result["yaml"] and result["name"]


def test_export_preserves_policy_and_explains_factory_limits(tmp_path, monkeypatch):
    import yaml
    from test_quorum_release import approve, fix
    from superqode.quorum.workflow import run_workflow

    monkeypatch.setenv("SUPERQODE_STATE_ROOT", str(tmp_path / "state"))
    root = _init_repo(tmp_path / "checkout")
    monkeypatch.chdir(root)
    cfg = default_workflow_config(phases=["build"], policy="unanimous", max_rounds=1)
    state = run_workflow(root, cfg, "private task", invoker=approve, writer_invoker=fix)
    args = ["workflow", "export", state["run_id"]]
    runner = CliRunner()
    exact = runner.invoke(quorum, args)
    assert exact.exit_code == 0 and "private task" not in exact.stdout
    assert workflow_config_from_dict(json.loads(exact.stdout)).to_dict() == cfg.to_dict()
    preset = runner.invoke(quorum, args + ["--factory"])
    assert preset.exit_code == 0, preset.output
    data = yaml.safe_load(preset.stdout)
    review = next(s for s in data["orchestration"]["stages"] if "quorum" in s)
    assert review["quorum"]["policy"] == "unanimous"
    assert "revision_loop" not in data["orchestration"]
    assert "approvals do not transfer" in preset.stderr
    assert not (root / ".superqode/factory.yaml").exists()
