"""Normal thread guest boundary and Studio ↔ Quorum round trips, without paid calls."""

import hashlib
import json
import uuid
from pathlib import Path

import pytest
import yaml

from saos_control import control  # noqa: F401
from test_desktop_service import wait_job
from test_quorum_workflow import _init_repo, _ballot

from superqode.desktop_service.service import DesktopService
from superqode.desktop_service.superagentos_worker import (
    apply_superagentos_thread_patch,
    stage_guest_patch,
)
from superqode.factory.templates import factory_template
from superqode.quorum import workflow
from superqode.quorum.factory_preset import (
    import_factory_to_quorum_config,
    inspect_project_factory,
    save_factory_preset,
)
from superqode.sandbox.superagentos import project_bundle


@pytest.fixture
def desktop_bridge(tmp_path):
    project = _init_repo(tmp_path / "repo")
    service = DesktopService(tmp_path / "state")
    try:
        yield service, service.open_project(str(project))["id"], project
    finally:
        service.close()


def test_thread_guest_manual_apply(desktop_bridge, control, monkeypatch):
    service, project, root = desktop_bridge
    source = root / "app.py"
    initial = source.read_text()
    (root / ".env").write_text("private")
    original = control.execute
    session = str(uuid.uuid4())
    identity = uuid.uuid4().hex

    def execute(p):
        if p["argv"][:3] == ["saos", "space", "status"]:
            space = p["argv"][-1]
            status = dict(
                id=identity,
                name=space,
                path="/work/" + space,
                available=True,
                overlay=False,
                mounted=False,
            )
            return json.dumps(status).encode(), b"", 0
        if p["argv"][:3] != ["saos", "agent", "run"]:
            return original(p)
        assert p["argv"][3:5] == ["codex", "--"]
        assert "--json" in p["argv"]
        if "Follow up" in " ".join(p["argv"]):
            assert "resume" in p["argv"] and session in p["argv"]
            assert "aé change" not in " ".join(p["argv"])
            answer = "Done"
        else:
            assert "Fix the sum" in " ".join(p["argv"])
            assert p["space"].startswith("thread-")
            (control.root / "dev" / p["space"] / "app.py").write_text("changed\n")
            answer = "aé change"
        events = [
            {"type": "thread.started", "thread_id": session},
            {"type": "item.completed", "item": {"type": "agent_message", "text": answer}},
            {"type": "turn.completed"},
        ]
        return "\n".join(json.dumps(e) for e in events).encode(), b"", 0

    monkeypatch.setattr(control, "execute", execute)
    params = dict(
        project=project,
        harness="superagentos:codex",
        provider="agent",
        model="codex",
        interaction_mode="code",
        execution_target="superagentos",
        prompt="Fix the sum",
        superagentos={"machine": "dev", "network_mode": "offline"},
    )
    job = service.dispatch("tasks.start", params)
    final = wait_job(service, job["id"], timeout=20)
    assert final["status"] == "completed", final
    assert final["result"]["superagentos"]["files_changed"] == ["app.py"]
    from superqode.desktop_service.conversations import answer

    assert answer(service, job["id"]) == "aé change"
    assert final["request"]["superagentos"]["machine"] == "dev"
    assert ".env" not in control.archives[0]
    assert source.read_text() == initial
    review = {"project": project, "job_id": job["id"]}
    with pytest.raises(ValueError):
        service.dispatch("threads.superagentos.preview", {**review, "project": "elsewhere"})
    before = service.dispatch("threads.superagentos.preview", review)
    assert "+changed" in before["diff"]
    assert not before["applied"]
    with pytest.raises(ValueError, match="Review"):
        service.dispatch("threads.superagentos.apply", review)
    review["patch_sha256"] = before["patch_sha256"]
    assert service.dispatch("threads.superagentos.apply", review)["applied"]
    assert source.read_text() == "changed\n"
    with pytest.raises(ValueError, match="already applied"):
        service.dispatch("threads.superagentos.apply", review)
    follow_up = service.dispatch(
        "tasks.start", {**params, "prompt": "Follow up", "parent_id": job["id"]}
    )
    second = wait_job(service, follow_up["id"], timeout=20)
    assert second["status"] == "completed", second
    assert not second["result"]["superagentos"]["has_changes"]
    assert second["result"]["superagentos"]["space"] == final["result"]["superagentos"]["space"]
    assert len(control.archives) == 1


def test_thread_stale_patch_refused(tmp_path):
    root = _init_repo(tmp_path / "checkout")
    job = tmp_path / "runs" / "check"
    job.mkdir(parents=True)
    patch = "diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1,2 +1 @@\n-def add(a, b):\n-    return a - b\n+new\n"
    receipt = stage_guest_patch(job, project_bundle(root), patch)
    assert all(p.is_file() for p in job.iterdir())
    (root / "app.py").write_text("human")
    with pytest.raises(ValueError):
        apply_superagentos_thread_patch(
            root, job, expected_sha256=receipt["patch_sha256"], receipt=receipt
        )
    assert (root / "app.py").read_text() == "human"


@pytest.mark.parametrize("phases", [["plan"], ["build"], ["plan", "build", "verify", "release"]])
def test_round_trip(desktop_bridge, phases):
    service, project, root = desktop_bridge
    params = dict(
        project=project,
        phases=phases,
        builder="codex",
        reviewers=["grok", "claude"],
        policy="unanimous",
        max_iterations=3,
        acceptance_criteria=["Preserve whitespace."],
    )
    preview = service.dispatch("quorum.factory.preview", params)
    assert not (root / ".superqode/factory.yaml").exists()
    params.update(confirmed=True, preview_digest=preview["preview_digest"])
    service.dispatch("quorum.factory.save", params)
    info = service.dispatch("quorum.factory.inspect", {"project": project})
    assert info["valid"] and info["closed_circuit_count"] == info["stage_count"]
    cfg = service.dispatch("quorum.factory.import", {**params, "factory_digest": info["digest"]})[
        "config"
    ]
    assert [s["phase"] for s in cfg["stages"]] == ["qa" if p == "verify" else p for p in phases]
    assert all(
        s["max_rounds"] == 3 and s["policy"] == "unanimous" and "Preserve whitespace." in s["goal"]
        for s in cfg["stages"]
    )
    if "release" in phases:
        assert cfg["stages"][-1]["human_gate"]
    with pytest.raises(ValueError, match="changed"):
        service.dispatch("quorum.factory.save", {**params, "overwrite_custom": True})


def test_factory_gate_and_prompt(tmp_path):
    root = _init_repo(tmp_path / "repo")
    target = Path(save_factory_preset(root, phases=["plan"], confirmed=True)["path"])
    data = yaml.safe_load(target.read_text())
    data["orchestration"]["stages"][0].update(goal="Address memory pressure", human_gate=True)
    data["data_context"]["requirements"] = {
        "memory": {"description": "Use less than 4GB", "stages": ["plan"], "checks": ["regression"]}
    }
    target.write_text(yaml.safe_dump(data))
    cfg = workflow.workflow_config_from_dict(
        import_factory_to_quorum_config(root, mode="producer_first")["config"]
    )
    prompts = []

    def invoke(member, prompt, cwd, timeout_s):
        prompts.append(prompt)
        return _ballot() if member == "grok" else "proposal"

    kwargs = dict(
        state_root=tmp_path / "state",
        invoker=invoke,
        writer_invoker=lambda *a: pytest.fail("Read-only stage requested a writer"),
    )
    result = workflow.run_workflow(root, cfg, "Review", **kwargs)
    assert result["status"] == "paused" and result["pending_human_gate"] == "plan", result["reason"]
    assert len(prompts) >= 2 and all(
        "Address memory pressure" in p and "Use less than 4GB" in p and "regression" in p
        for p in prompts
    )
    count = len(prompts)
    resumed = workflow.run_workflow(
        root, cfg, "Review", **kwargs, resume=True, run_id=result["run_id"]
    )
    assert resumed["status"] == "completed" and "pending_human_gate" not in resumed
    assert len(prompts) == count


def test_plain_studio_template(tmp_path):
    root = _init_repo(tmp_path / "project")
    path = root / ".superqode/factory.yaml"
    path.parent.mkdir(exist_ok=True)
    data = factory_template(local=True)
    path.write_text(yaml.safe_dump(data))
    assert inspect_project_factory(root)["valid"]
    cfg = import_factory_to_quorum_config(root, max_provider_calls=8)["config"]
    assert cfg["max_provider_calls"] == 8
    assert [s["phase"] for s in cfg["stages"]] == ["plan", "build", "qa"]
    assert cfg["stages"][-1]["human_gate"]
    data["orchestration"]["stages"][0]["mode"] = "write"
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ValueError, match="single build"):
        import_factory_to_quorum_config(root)


def test_monitor_error_is_not_a_confirmed_edit(tmp_path):
    class Watcher:
        def poll_mutated(self, **kwargs):
            raise OSError("monitor unavailable")

    original = tmp_path / "archive"
    original.write_text("original")
    data = {
        "applied": True,
        "pre_apply_archive_records": [
            {
                "path": "app.py",
                "backup_path": str(original),
                "sha256": hashlib.sha256(original.read_bytes()).hexdigest(),
                "mode": original.stat().st_mode & 0o777,
            }
        ],
    }
    assert not workflow._surface_concurrent_archived_edits(data, watcher=Watcher())
    assert "monitor unavailable" in data["apply_warning"]
    assert not data.get("concurrent_archived_edits")


def test_imported_build_review_needs_explicit_apply(tmp_path):
    from test_quorum_release import approve, fix

    root = _init_repo(tmp_path / "repo")
    save_factory_preset(root, phases=["build"], confirmed=True, max_iterations=1)
    cfg = workflow.workflow_config_from_dict(import_factory_to_quorum_config(root)["config"])
    state = tmp_path / "state"
    result = workflow.run_workflow(
        root, cfg, "Correct the operator", state_root=state, invoker=approve, writer_invoker=fix
    )
    assert result["can_apply"], result["reason"]
    assert [s["id"] for s in result["stages"]] == ["implement"]
    assert "a - b" in (root / "app.py").read_text()
    workflow.apply_workflow(root, result["run_id"], result["candidate_digest"], state_root=state)
    assert "a + b" in (root / "app.py").read_text()


def test_saved_teams_target_and_revisions(desktop_bridge):
    service, project, root = desktop_bridge
    params = dict(
        project=project,
        phases=["plan", "build"],
        builder="codex",
        reviewers=["claude"],
        policy="unanimous",
        execution_target="superagentos",
    )
    path = root / ".superqode/factory.yaml"
    preview = service.dispatch("quorum.factory.preview", params)
    service.dispatch(
        "quorum.factory.save",
        {**params, "preview_digest": preview["preview_digest"], "confirmed": True},
    )
    original = path.read_bytes()
    with pytest.raises(ValueError, match="superagentos"):
        import_factory_to_quorum_config(root)
    data = yaml.safe_load(original)
    data["orchestration"]["stages"][0]["quorum"]["members"] = ["grok"]
    path.write_text(yaml.safe_dump(data))
    cfg = import_factory_to_quorum_config(
        root,
        use_selected_team=False,
        execution_target="superagentos",
        superagentos={"machine": "dev"},
    )["config"]
    assert [s["reviewers"] for s in cfg["stages"]] == [["grok"], ["claude"]]
    replaced = path.read_bytes()
    updated = service.dispatch("quorum.factory.preview", params)
    service.dispatch(
        "quorum.factory.save",
        {
            **params,
            "preview_digest": updated["preview_digest"],
            "overwrite_custom": True,
            "confirmed": True,
        },
    )
    revisions = root / ".superqode/factory-studio/revisions"
    assert (revisions / (hashlib.sha256(replaced).hexdigest() + ".yaml")).read_bytes() == replaced
    assert path.read_bytes() == original


def test_guest_does_not_push_when_target_network_drifted(desktop_bridge, control):
    service, project, root = desktop_bridge
    request = dict(
        project=project,
        harness="superagentos:codex",
        provider="agent",
        model="codex",
        interaction_mode="code",
        execution_target="superagentos",
        prompt="A test",
        superagentos={"machine": "dev", "network_mode": "nat"},
    )
    original = (root / "app.py").read_bytes()
    job = service.dispatch("tasks.start", request)
    assert wait_job(service, job["id"], timeout=20)["status"] == "failed"
    assert not control.archives and not control.agents
    assert (root / "app.py").read_bytes() == original
    with pytest.raises(ValueError, match="guest CLI"):
        service.dispatch("tasks.start", {**request, "provider": "ollama", "harness": "core"})


def test_guest_create_delete_and_late_editor_save(tmp_path):
    from superqode.desktop_service.superagentos_worker import review_guest_patch

    root = _init_repo(tmp_path / "repo")
    job = tmp_path / "runs" / "job"
    job.mkdir(parents=True)
    patch = """diff --git a/app.py b/app.py
deleted file mode 100644
--- a/app.py
+++ /dev/null
@@ -1,2 +0,0 @@
-def add(a, b):
-    return a - b
diff --git a/replacement.py b/replacement.py
new file mode 100644
--- /dev/null
+++ b/replacement.py
@@ -0,0 +1 @@
+replacement
"""
    receipt = stage_guest_patch(job, project_bundle(root), patch)
    with (root / "app.py").open("a") as editor:
        apply_superagentos_thread_patch(
            root, job, expected_sha256=receipt["patch_sha256"], receipt=receipt
        )
        editor.write("editor save")
    assert not (root / "app.py").exists()
    assert (root / "replacement.py").read_text() == "replacement\n"
    assert "app.py" in review_guest_patch(job, receipt)["apply_warning"]


def test_root_picker_only_advertises_running_local_services(monkeypatch, tmp_path):
    from superqode.desktop_service.connect_workflow import connection_menu
    from superqode.providers import connection_profiles
    from superqode.quorum import local_reviewer

    monkeypatch.setattr(
        connection_profiles,
        "detected_chips",
        lambda root: [connection_profiles.DetectedChip("Installed", "local", "mlx")],
    )
    monkeypatch.setattr(local_reviewer, "_api", lambda method, timeout: {"models": []})

    def probe(engine, path, timeout):
        assert path == "/v1/models" and timeout < 1
        if engine == "lmstudio":
            return {"data": []}
        raise ValueError("offline")

    monkeypatch.setattr(local_reviewer, "_openai_api", probe)
    menu = connection_menu(tmp_path, "root")
    assert [item["target"] for item in menu["detected"]] == ["ollama", "lmstudio"]


def test_cli_catalog_only_includes_native_cli_transports(desktop_bridge, monkeypatch):
    from superqode.desktop_service import connect_workflow
    from superqode.providers.connection_profiles import list_connection_profiles

    service, project, _ = desktop_bridge
    monkeypatch.setattr(connect_workflow, "_running_local_chips", lambda: [])
    cli = service.dispatch("connect.menu", {"project": project, "menu": "cli"})
    rows = cli["rows"]
    expected = {
        p.id
        for p in list_connection_profiles("vendors")
        if p.transport == "CLI" and p.connector == "runtime"
    }
    assert {"codex", "antigravity", "grok-cli", "muse"} <= expected
    assert {row["id"] for row in rows} == expected
    assert all(row["name"].endswith(" CLI") and row["menu"] == "cli" for row in rows)
    assert all(row["route"]["id"] == "connection:" + row["id"] for row in rows)
    root = service.dispatch("connect.menu", {"project": project, "menu": "root"})
    assert {row["id"] for row in root["cli_rows"]} == expected
    assert not {"codex-sdk", "gemini-cli", "antigravity-acp"} & expected


def test_model_hosts_accept_direct_api_keys():
    from superqode.desktop_service import connections

    catalog = {row["id"]: row for row in connections.list_connections({}, include_models=False)}
    for host in ("openrouter", "baseten", "doubleword", "fireworks", "together"):
        assert catalog[host]["category"] == "Model Hosts" and catalog[host]["key_supported"]
        credentials = {}
        connections.install(credentials, {"provider": host, "key": "example-test-key"})
        assert credentials == {host: "example-test-key"}
        assert set(connections.environment(credentials).values()) == {"example-test-key"}
    with pytest.raises(ValueError):
        connections.key_provider("azure")


def test_test_template_keeps_checks_only_gate(desktop_bridge):
    service, project, root = desktop_bridge
    params = dict(
        project=project,
        phases=["plan", "build", "verify"],
        builder="codex",
        reviewers=["claude"],
        checks_only=True,
    )
    preview = service.dispatch("quorum.factory.preview", params)
    service.dispatch(
        "quorum.factory.save",
        {**params, "preview_digest": preview["preview_digest"], "confirmed": True},
    )
    cfg = import_factory_to_quorum_config(root)["config"]
    assert cfg["checks_only"] and cfg["stages"][-1]["phase"] == "qa"
    assert "verify" not in preview["closed_circuit_stages"]


def test_xp_template_preserves_test_first_proposal(tmp_path):
    root = _init_repo(tmp_path / "project")
    path = root / ".superqode/factory.yaml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(yaml.safe_dump(factory_template("xp", local=True)))
    stages = import_factory_to_quorum_config(root)["config"]["stages"]
    assert [s["phase"] for s in stages] == ["plan", "plan", "build", "qa"]
    assert "failing test" in stages[1]["goal"]
