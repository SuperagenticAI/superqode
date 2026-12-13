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
