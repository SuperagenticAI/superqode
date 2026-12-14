"""Real Studio admission in a temporary project. Only the model worker is stubbed."""

import pytest

from test_factory_definition import project  # noqa: F401
from test_factory_studio import studio  # noqa: F401
from test_desktop_companion import pair, ORIGIN


def test_mobile_factory_scope_revision_and_retry(studio, monkeypatch):
    _, root, service = studio
    pid = service.open_project(str(root))["id"]
    access = service.companion
    from types import SimpleNamespace

    access.config.update(enabled=True, private_url=ORIGIN)
    access.server = SimpleNamespace(running=True, stop=lambda: None)
    profile = access.handle(
        "remote.profiles.save",
        dict(
            project=pid,
            name="Home",
            harness="core",
            provider="ollama",
            model="fixture",
            local_only=False,
        ),
    )
    _, device = pair(access, profile)

    def configure(**kwargs):
        return access.handle("remote.factory.grant", dict(id=device["id"], project=pid, **kwargs))

    def launch(key, **kwargs):
        return access.rpc(device, "factory.launch", {**request, **kwargs}, key)

    revision = configure()["revision"]
    request = dict(
        project=pid,
        revision=revision,
        source="watch",
        confirmed=True,
        goal="Test the saved factory",
    )
    with pytest.raises(PermissionError):
        launch("unauthorized")
    configure(mode="phone", revision=revision)
    with pytest.raises(PermissionError):
        launch("watch-off")
    configure(mode="watch", revision=revision)
    assert access.rpc(device, "factory.list", {"project": pid})["launch"]["revision"] == revision
    with pytest.raises(ValueError):
        launch("override", factory_action="apply")
    with pytest.raises(PermissionError):
        launch("stale", revision="old")
    calls = []

    def start(project, kind, params):
        calls.append((project, kind, params))
        return {"id": "worker"}

    monkeypatch.setattr(service, "start", start)
    result = launch("once")
    assert result["started"] and launch("once") == result
    assert (
        len(calls) == 1 and calls[0][1] == "factory" and calls[0][2]["factory_action"] == "worker"
    )
    assert calls[0][2]["run"] == result["run"]
    path = root / ".superqode/factory.yaml"
    path.write_text(path.read_text() + "\n# revision changed\n")
    with pytest.raises(PermissionError):
        launch("changed")
    access.handle("remote.devices.grant", dict(id=device["id"], profile=profile["id"], allow=False))
    access.handle("remote.devices.grant", dict(id=device["id"], profile=profile["id"], allow=True))
    assert "launch" not in access.rpc(device, "factory.list", {"project": pid})


def test_mobile_factory_template_create_cancel_and_grant_all(studio, tmp_path, monkeypatch):
    from types import SimpleNamespace

    _, root, service = studio
    # Create a fresh second project with no factory.yaml yet
    fresh_dir = tmp_path / "fresh-project"
    fresh_dir.mkdir()
    pid_existing = service.open_project(str(root))["id"]
    pid_fresh = service.open_project(str(fresh_dir))["id"]
    access = service.companion
    access.config.update(enabled=True, private_url=ORIGIN)
    access.server = SimpleNamespace(running=True, stop=lambda: None)

    p1 = access.handle(
        "remote.profiles.save",
        dict(
            project=pid_existing,
            name="Existing",
            harness="workbench",
            provider="ollama",
            model="fixture",
            local_only=False,
        ),
    )
    p2 = access.handle(
        "remote.profiles.save",
        dict(
            project=pid_fresh,
            name="Fresh",
            harness="workbench",
            provider="ollama",
            model="fixture",
            local_only=False,
        ),
    )
    _, device = pair(access, p1)
    access.handle("remote.devices.grant", dict(id=device["id"], profile=p2["id"], allow=True))
    device = service._all("SELECT * FROM companion_devices WHERE id=?", (device["id"],))[0]

    # 1. Create starter factory from iOS template on fresh project
    created = access.rpc(
        device,
        "factory.template.create",
        dict(
            project=pid_fresh,
            template="feature-tests",
            name="Mobile Feature Factory",
            include_verify=True,
            include_gate=True,
        ),
        "tpl-create-1",
    )
    assert created["created"] is True
    assert (fresh_dir / ".superqode" / "factory.yaml").is_file()
    yaml_text = (fresh_dir / ".superqode" / "factory.yaml").read_text()
    assert "Mobile Feature Factory" in yaml_text
    assert "kind: gate" in yaml_text

    # Explicit replace=False guards existing factory; default backs up to .bak and replaces
    with pytest.raises(ValueError, match="already has a saved factory"):
        access.rpc(
            device,
            "factory.template.create",
            dict(project=pid_existing, template="bugfix-regression", replace=False),
            "tpl-overwrite-blocked",
        )
    replaced = access.rpc(
        device,
        "factory.template.create",
        dict(project=pid_fresh, template="bugfix-regression", name="Replaced Factory"),
        "tpl-overwrite-default",
    )
    assert replaced["created"] is True
    assert (fresh_dir / ".superqode" / "factory.yaml.bak").is_file()
    assert "Mobile Feature Factory" in (fresh_dir / ".superqode" / "factory.yaml.bak").read_text()
    assert "Replaced Factory" in (fresh_dir / ".superqode" / "factory.yaml").read_text()

    # 2. 1-click grant_all enables watch+phone Factory trials across shared projects with valid factories
    granted = access.handle("remote.factory.grant_all", dict(id=device["id"], mode="watch"))
    assert pid_existing in granted["projects"]
    assert (
        access.rpc(device, "factory.list", {"project": pid_existing})["launch"]["mode"] == "watch"
    )

    # 3. factory.cancel dispatches cleanly to backend
    cancelled_calls = []
    orig_dispatch = service.dispatch

    def spy_dispatch(method, params):
        if method == "factory.cancel":
            cancelled_calls.append(params)
            return {"ok": True}
        return orig_dispatch(method, params)

    monkeypatch.setattr(service, "dispatch", spy_dispatch)
    res = access.rpc(
        device, "factory.cancel", dict(project=pid_existing, run="run-123"), "cancel-1"
    )
    assert res["cancelled"] is True
    assert cancelled_calls == [{"project": pid_existing, "run": "run-123"}]
