"""Mac-chosen companion permissions and approvals that outlive one turn.

A phone cannot choose or raise its own permission level. The Mac sets it per
shared connection, and "Allow for this conversation" keeps later turns of the
same conversation prompt-free even though every turn is a fresh worker process.
"""

import io
import json
from types import SimpleNamespace

import pytest

from test_desktop_companion import companion, pair, PRINCIPAL, ORIGIN  # noqa: F401
from test_desktop_service import desktop  # noqa: F401


def share(access, project, **extra):
    return access.handle(
        "remote.profiles.save",
        {
            "project": project["id"],
            "name": "Home model",
            "harness": "core",
            "provider": "ollama",
            "model": "fixture",
            "local_only": False,
            **extra,
        },
    )


def record_starts(service, monkeypatch):
    recorded = []

    def start(project, kind, params):
        recorded.append(params)
        return {"id": "recorded-run"}

    monkeypatch.setattr(service, "start", start)
    return recorded


def test_companion_permission_defaults_to_auto_edit(companion, monkeypatch):
    service, project, _, profile, access = companion
    assert profile["companion_permission"] == "auto-edit"
    _, device = pair(access, profile)
    recorded = record_starts(service, monkeypatch)
    access.rpc(device, "tasks.start", {"profile": profile["id"], "prompt": "hi"}, "default")
    assert recorded[0]["permission_mode"] == "auto-edit"
    catalog = access.rpc(device, "companion.catalog", {})
    note = next(p["permission_note"] for p in catalog["profiles"] if p["id"] == profile["id"])
    assert "Auto-edit" in note


def test_mac_can_allow_phone_tasks_to_run_without_prompts(companion, monkeypatch):
    service, project, _, profile, access = companion
    updated = share(access, project, companion_permission="full")
    assert updated["companion_permission"] == "full"
    _, device = pair(access, updated)
    recorded = record_starts(service, monkeypatch)
    access.rpc(device, "tasks.start", {"profile": updated["id"], "prompt": "hi"}, "full")
    assert recorded[0]["permission_mode"] == "full"
    catalog = access.rpc(device, "companion.catalog", {})
    note = next(p["permission_note"] for p in catalog["profiles"] if p["id"] == updated["id"])
    assert "Full" in note


def test_invalid_companion_permission_is_refused(companion):
    _, project, _, _, access = companion
    with pytest.raises(ValueError, match="Auto-edit or Full"):
        share(access, project, companion_permission="yolo")


def test_resaving_without_a_permission_keeps_the_mac_choice(companion):
    _, project, _, profile, access = companion
    share(access, project, companion_permission="full")
    # The allow-list editor re-saves the profile without the permission field.
    updated = access.handle(
        "remote.profiles.save",
        {
            "project": project["id"],
            "name": "Home model",
            "harness": "core",
            "provider": "ollama",
            "model": "fixture",
            "local_only": False,
            "allowed_harnesses": ["core"],
        },
    )
    assert updated["companion_permission"] == "full"


def test_phone_connection_switch_cannot_change_the_permission(companion):
    _, project, _, profile, access = companion
    share(access, project, companion_permission="full")
    _, device = pair(access, profile)
    switched = access.rpc(
        device,
        "project.connection",
        {"project": project["id"], "harness": "core", "provider": "ollama", "model": "fixture"},
        "switch",
    )
    assert switched["companion_permission"] == "full"
    assert access.profiles(device)[0]["companion_permission"] == "full"
    # Extra permission fields from the phone are rejected outright.
    with pytest.raises(ValueError, match="Unsupported"):
        access.rpc(
            device,
            "project.connection",
            {
                "project": project["id"],
                "harness": "core",
                "provider": "ollama",
                "model": "fixture",
                "companion_permission": "full",
            },
            "inject",
        )


def test_queue_uses_the_mac_permission_and_may_run_full_entries(companion, monkeypatch):
    service, project, _, profile, access = companion
    updated = share(access, project, companion_permission="full")
    _, phone = pair(access, updated, ["read", "tasks", "queue"])
    access.rpc(phone, "queue.add", {"profile": updated["id"], "prompt": "queued"}, "enqueue")
    request = service.task_queues.list(project["id"])["items"][0]["request"]
    assert request["permission_mode"] == "full"
    recorded = record_starts(service, monkeypatch)
    current = access.rpc(phone, "queue.list", {"project": project["id"]})
    access.rpc(
        phone, "queue.run", {"project": project["id"], "revision": current["revision"]}, "run"
    )
    assert recorded and recorded[0]["permission_mode"] == "full"


def test_queue_still_refuses_full_when_the_mac_kept_auto_edit(companion):
    service, project, _, profile, access = companion
    _, phone = pair(access, profile, ["read", "tasks", "queue"])
    service.dispatch(
        "queue.add",
        {
            "project": project["id"],
            "prompt": "Mac only",
            "harness": profile["harness"],
            "provider": profile["provider"],
            "model": profile["model"],
            "permission_mode": "full",
        },
    )
    current = access.rpc(phone, "queue.list", {"project": project["id"]})
    with pytest.raises(PermissionError, match="permission override"):
        access.rpc(
            phone, "queue.run", {"project": project["id"], "revision": current["revision"]}, "run"
        )
    assert not service._all("SELECT id FROM jobs")


class FakeWorker:
    """Captures the request handed to the worker without launching a process."""

    last = None

    def __init__(self, argv, **kwargs):
        self.pid = 2**31 - 1
        self.stdin = io.StringIO()
        self.stdout = io.StringIO("")
        self.stderr = io.StringIO("")
        self.returncode = 0
        FakeWorker.last = self

    def wait(self, timeout=None):
        return 0

    def poll(self):
        return 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def patch_worker(monkeypatch):
    """Replace only the worker launch; git and other helpers keep real Popen."""
    from superqode.desktop_service import service as service_module

    real = service_module.subprocess.Popen

    def popen(argv, **kwargs):
        if argv[1:4] == ["-u", "-m", "superqode.desktop_service.worker"]:
            return FakeWorker(argv, **kwargs)
        return real(argv, **kwargs)

    monkeypatch.setattr(service_module.subprocess, "Popen", popen)


def seed_completed_root(service, project, root):
    from superqode.harness.catalog import resolve_harness

    digest = resolve_harness("core", root=root).digest
    request = {
        "harness": "core",
        "provider": "ollama",
        "model": "fixture",
        "prompt": "first",
        "interaction_mode": "code",
    }
    result = {"session_id": "native-1", "native_continuity": True, "harness_digest": digest}
    service._write(
        "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?)",
        (
            "root-run",
            project["id"],
            "task",
            "first",
            "completed",
            json.dumps(request),
            json.dumps(result),
            1,
            1,
        ),
    )
    return request


def approve_root(service, scope):
    service.pending["root-run"] = "req-1"
    service.processes["root-run"] = SimpleNamespace(stdin=io.StringIO())
    service.dispatch(
        "jobs.approve",
        {"id": "root-run", "request_id": "req-1", "allow": True, "scope": scope},
    )
    # The approved turn finishes; the conversation root stays completed.
    service._write("UPDATE jobs SET status='completed' WHERE id='root-run'")
    service.processes.pop("root-run", None)


def test_allow_for_this_conversation_covers_later_phone_turns(desktop, monkeypatch):
    service, project, root = desktop
    request = seed_completed_root(service, project, root)
    approve_root(service, "conversation")
    assert service._all(
        "SELECT 1 FROM conversation_approvals WHERE project=? AND conversation=?",
        (project["id"], "root-run"),
    )
    patch_worker(monkeypatch)
    service.dispatch(
        "tasks.start",
        {
            "project": project["id"],
            **request,
            "prompt": "next",
            "parent_id": "root-run",
            # A phone reply arrives as Auto-edit; the remembered approval wins.
            "permission_mode": "auto-edit",
            "command_id": "next-turn",
        },
    )
    sent = json.loads(FakeWorker.last.stdin.getvalue())
    assert sent["permission_mode"] == "full"
    assert sent["_continuity"]["conversation_id"] == "root-run"


def test_once_approval_does_not_cover_later_turns(desktop, monkeypatch):
    service, project, root = desktop
    request = seed_completed_root(service, project, root)
    approve_root(service, "once")
    assert not service._all("SELECT 1 FROM conversation_approvals")
    patch_worker(monkeypatch)
    service.dispatch(
        "tasks.start",
        {
            "project": project["id"],
            **request,
            "prompt": "next",
            "parent_id": "root-run",
            "permission_mode": "auto-edit",
            "command_id": "next-turn",
        },
    )
    sent = json.loads(FakeWorker.last.stdin.getvalue())
    assert sent["permission_mode"] == "auto-edit"


def test_session_permission_full_persists_and_ask_clears_it(desktop):
    service, project, root = desktop
    seed_completed_root(service, project, root)
    service._write("UPDATE jobs SET status='running' WHERE id='root-run'")
    service.processes["root-run"] = SimpleNamespace(stdin=io.StringIO())
    service.dispatch("jobs.session_permission", {"id": "root-run", "mode": "full"})
    assert service._all(
        "SELECT 1 FROM conversation_approvals WHERE project=? AND conversation=?",
        (project["id"], "root-run"),
    )
    service.dispatch("jobs.session_permission", {"id": "root-run", "mode": "ask"})
    assert not service._all("SELECT 1 FROM conversation_approvals")
    service.processes.pop("root-run", None)
