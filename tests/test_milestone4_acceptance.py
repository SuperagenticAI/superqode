"""Beta acceptance and stress tests for Milestone 4 collaboration & isolation invariants.

Covers the exit criteria from docs/design/superagents-apple-experience.md:
- Worktree coordination: shared repo decisions vs isolated private agent memories
- Optimistic concurrency on shared repo decisions (no silent overwrites)
- Cyclic (A -> B -> A) and multi-hop (A -> B -> C) consultation rejection
- Stale branch/worktree file-blob detection without cross-worktree false positives
- Remote revocation, multi-device scope isolation, and idempotent promotion
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess

import pytest

from superqode.desktop_service.remote_access import RemoteAccess
from superqode.desktop_service import remote_rpc
from superqode.desktop_service.service import DesktopService
from superqode.memory.specmem_core import RevisionConflictError


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _init_git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-b", "main")
    _git(path, "config", "user.email", "test@superqode.local")
    _git(path, "config", "user.name", "SuperQode Test")
    (path / "api").mkdir(exist_ok=True)
    (path / "api" / "contract.json").write_text('{"version": 1}\n', encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-m", "initial")
    return path


def test_worktree_coordination_shared_decisions_and_optimistic_concurrency(tmp_path):
    main_repo = _init_git_repo(tmp_path / "app-main")
    wt_dir = tmp_path / "app-wt-feature"
    _git(main_repo, "worktree", "add", "-b", "feature/v2", str(wt_dir))

    service = DesktopService(tmp_path / "state")
    try:
        main_proj = service.dispatch("projects.open", {"path": str(main_repo)})["id"]
        wt_proj = service.dispatch("projects.open", {"path": str(wt_dir)})["id"]

        atlas = service.dispatch("superagents.create", {"project": main_proj, "name": "Atlas"})
        nova = service.dispatch("superagents.create", {"project": wt_proj, "name": "Nova"})
        assert atlas["repo_id"] == nova["repo_id"]

        # Private agent memories stay isolated between worktree Superagents.
        private_mem = service.dispatch(
            "superagents.memory.remember",
            {
                "agent_id": atlas["id"],
                "content": "Atlas private WIP note about local fixture seed.",
                "file_paths": ["api/contract.json"],
                "symbols": ["contract_v1"],
            },
        )["record"]
        assert (
            service.dispatch(
                "superagents.memory.recall",
                {"agent_id": nova["id"], "project": wt_proj, "query": "fixture seed contract_v1"},
            )["items"]
            == []
        )

        # Promote a verified decision to repo scope -> Nova in sibling worktree recalls it!
        shared = service.dispatch(
            "superagents.memory.promote",
            {
                "agent_id": atlas["id"],
                "memory_id": private_mem["id"],
                "expected_revision": 1,
            },
        )["record"]
        assert shared["scope"] == "repo"

        nova_hits = service.dispatch(
            "superagents.memory.recall",
            {"agent_id": nova["id"], "project": wt_proj, "query": "fixture seed contract_v1"},
        )
        assert len(nova_hits["items"]) == 1
        assert nova_hits["items"][0]["record"]["id"] == shared["id"]

        # Optimistic concurrency: Atlas updates shared rev 1 -> rev 2; Nova's stale rev 1 write is rejected.
        updated = service.dispatch(
            "superagents.memory.correct",
            {
                "agent_id": atlas["id"],
                "memory_id": shared["id"],
                "expected_revision": 1,
                "content": "Shared contract v1 requires deterministic fixture seed.",
            },
        )["record"]
        assert updated["revision"] == 2
        with pytest.raises(RevisionConflictError):
            service.dispatch(
                "superagents.memory.correct",
                {
                    "agent_id": nova["id"],
                    "memory_id": shared["id"],
                    "expected_revision": 1,
                    "content": "Conflicting overwrite from worktree",
                },
            )

        # Stale branch/worktree check: modifying api/contract.json ONLY in the worktree marks
        # the file-anchored repo decision stale in the worktree while staying current on main.
        (wt_dir / "api" / "contract.json").write_text('{"version": 2}\n', encoding="utf-8")
        wt_recall = service.dispatch(
            "superagents.memory.recall",
            {"agent_id": nova["id"], "project": wt_proj, "query": "contract_v1 deterministic"},
        )
        assert wt_recall["items"] == []
        assert len(wt_recall["stale"]) == 1

        main_recall = service.dispatch(
            "superagents.memory.recall",
            {"agent_id": atlas["id"], "project": main_proj, "query": "contract_v1 deterministic"},
        )
        assert any(item["record"]["id"] == updated["id"] for item in main_recall["items"])
        assert main_recall["stale"] == []
    finally:
        service.close()


def test_cyclic_and_multihop_consultation_rejected(tmp_path):
    repo_a = _init_git_repo(tmp_path / "svc-a")
    repo_b = _init_git_repo(tmp_path / "svc-b")
    repo_c = _init_git_repo(tmp_path / "svc-c")

    service = DesktopService(tmp_path / "state")
    try:
        pa = service.dispatch("projects.open", {"path": str(repo_a)})["id"]
        pb = service.dispatch("projects.open", {"path": str(repo_b)})["id"]
        pc = service.dispatch("projects.open", {"path": str(repo_c)})["id"]

        a = service.dispatch("superagents.create", {"project": pa, "name": "ServiceA"})
        b = service.dispatch("superagents.create", {"project": pb, "name": "ServiceB"})
        c = service.dispatch("superagents.create", {"project": pc, "name": "ServiceC"})

        service.dispatch(
            "superagents.memory.remember",
            {"agent_id": b["id"], "content": "ServiceB emits CloudEvents v1.0."},
        )

        # Single hop A -> B succeeds and returns provenance chain.
        hop1 = service.dispatch(
            "superagents.consult",
            {
                "target_agent_id": b["id"],
                "requester_agent_id": a["id"],
                "query": "CloudEvents",
            },
        )
        assert hop1["read_only"] is True
        assert hop1["hop_depth"] == 1
        assert hop1["consult_chain"] == [a["id"], b["id"]]

        # Cyclic A -> B -> A is rejected.
        with pytest.raises(ValueError, match="Cyclic"):
            service.dispatch(
                "superagents.consult",
                {
                    "target_agent_id": a["id"],
                    "requester_agent_id": b["id"],
                    "consult_chain": hop1["consult_chain"],
                    "query": "CloudEvents",
                },
            )

        # Multi-hop A -> B -> C is rejected (single-hop bound).
        with pytest.raises(ValueError, match="single hop"):
            service.dispatch(
                "superagents.consult",
                {
                    "target_agent_id": c["id"],
                    "requester_agent_id": b["id"],
                    "consult_chain": hop1["consult_chain"],
                    "query": "CloudEvents",
                },
            )
    finally:
        service.close()


def test_remote_promote_idempotency_and_scope_enforcement(tmp_path):
    repo_a = _init_git_repo(tmp_path / "remote-a")
    repo_b = _init_git_repo(tmp_path / "remote-b")
    service = DesktopService(tmp_path / "state")
    try:
        pa = service.dispatch("projects.open", {"path": str(repo_a)})["id"]
        pb = service.dispatch("projects.open", {"path": str(repo_b)})["id"]
        atlas = service.dispatch("superagents.create", {"project": pa, "name": "Atlas"})
        beta = service.dispatch("superagents.create", {"project": pb, "name": "Beta"})
        mem = service.dispatch(
            "superagents.memory.remember",
            {"agent_id": atlas["id"], "content": "Use strict mode for API schema validation."},
        )["record"]

        access = service.companion
        access.config["enabled"] = True
        prof_a = access.handle(
            "remote.profiles.save",
            {
                "project": pa,
                "name": "Repo A",
                "harness": "core",
                "provider": "openai",
                "model": "gpt-4o-mini",
                "local_only": False,
            },
        )
        prof_b = access.handle(
            "remote.profiles.save",
            {
                "project": pb,
                "name": "Repo B",
                "harness": "core",
                "provider": "openai",
                "model": "gpt-4o-mini",
                "local_only": False,
            },
        )

        def _reg(dev_id: str, prof_id: str):
            service._write(
                "INSERT INTO companion_devices(id,name,token_hash,profiles,permissions,created,expires,revoked,principal) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    dev_id,
                    dev_id,
                    "hash_" + dev_id,
                    json.dumps([prof_id]),
                    json.dumps(["read", "tasks"]),
                    1.0,
                    9_999_999_999.0,
                    None,
                    "user@example.com",
                ),
            )
            return service._all("SELECT * FROM companion_devices WHERE id=?", (dev_id,))[0]

        phone_a = _reg("phone_a_m4", prof_a["id"])
        phone_b = _reg("phone_b_m4", prof_b["id"])

        # Phone A can promote Atlas's memory idempotently.
        res1 = remote_rpc.dispatch(
            access,
            phone_a,
            "superagents.memory.promote",
            {"agent_id": atlas["id"], "memory_id": mem["id"], "expected_revision": 1},
            "idem-promote-1",
        )
        res2 = remote_rpc.dispatch(
            access,
            phone_a,
            "superagents.memory.promote",
            {"agent_id": atlas["id"], "memory_id": mem["id"], "expected_revision": 1},
            "idem-promote-1",
        )
        assert res1 == res2
        assert res1["record"]["scope"] == "repo"

        # Phone B cannot promote Atlas's memory (different repo scope).
        with pytest.raises(PermissionError):
            remote_rpc.dispatch(
                access,
                phone_b,
                "superagents.memory.promote",
                {"agent_id": atlas["id"], "memory_id": mem["id"], "expected_revision": 1},
                "idem-promote-unauth",
            )
        assert beta["id"] != atlas["id"]

        # Route disclosure in companion.catalog is explicit and honest (no hidden cloud relay).
        catalog = remote_rpc.dispatch(access, phone_a, "companion.catalog", {}, None)
        assert catalog["features"]["superagents"] is True
        assert catalog["features"]["superagents_consult"] is True
        assert catalog["features"]["route"]["relay_enabled"] is False
        assert catalog["features"]["route"]["local_first"] is True

        # Revoked device is rejected immediately.
        revoked_phone = {**phone_a, "revoked": 1234.0}
        with pytest.raises(PermissionError, match="revoked"):
            remote_rpc.dispatch(access, revoked_phone, "superagents.list", {}, None)

        # Remote Off rejects companion calls while keeping local sessions & pairings intact.
        access.config["enabled"] = False
        with pytest.raises(PermissionError, match="turned off"):
            remote_rpc.dispatch(access, phone_a, "superagents.list", {}, None)
        # Local Mac access to Superagents remains unaffected.
        assert len(service.dispatch("superagents.list", {})) == 2
    finally:
        service.close()


def test_agent_space_settings_json_migration_and_restart(tmp_path):
    home_a = tmp_path / "space-a"
    home_b = tmp_path / "space-b"
    home_a.mkdir()
    home_b.mkdir()
    state = tmp_path / "state"

    # Simulate legacy raw (non-JSON) string in settings table alongside unrelated setting.
    s1 = DesktopService(state)
    try:
        s1.dispatch("settings.set", {"key": "theme", "value": "dark"})
        s1._write(
            "INSERT OR REPLACE INTO settings(key, value) VALUES('agent_space_home', ?)",
            (str(home_a.resolve()),),
        )
        got = s1.dispatch("settings.get", {})
        assert got["agent_space_home"] == str(home_a.resolve())
        assert got["theme"] == "dark"
    finally:
        s1.close()

    # Restart, change folder, restart again, then clear.
    s2 = DesktopService(state)
    try:
        assert s2.dispatch("settings.get", {})["agent_space_home"] == str(home_a.resolve())
        s2.dispatch("agent_space.home.set", {"path": str(home_b)})
    finally:
        s2.close()

    s3 = DesktopService(state)
    try:
        assert s3.dispatch("settings.get", {})["agent_space_home"] == str(home_b.resolve())
        s3.dispatch("agent_space.home.set", {"path": ""})
        got = s3.dispatch("settings.get", {})
        assert "agent_space_home" not in got
        assert got["theme"] == "dark"
    finally:
        s3.close()


def test_session_only_phone_denied_superagents_and_alias_conflicts_rejected(tmp_path):
    repo_a = _init_git_repo(tmp_path / "sec-a")
    repo_b = _init_git_repo(tmp_path / "sec-b")
    service = DesktopService(tmp_path / "state")
    try:
        pa = service.dispatch("projects.open", {"path": str(repo_a)})["id"]
        pb = service.dispatch("projects.open", {"path": str(repo_b)})["id"]
        atlas = service.dispatch("superagents.create", {"project": pa, "name": "Atlas"})
        beta = service.dispatch("superagents.create", {"project": pb, "name": "Beta"})
        service.dispatch(
            "superagents.memory.remember",
            {"agent_id": atlas["id"], "content": "Secret project architecture detail."},
        )
        # Seed a task so session-only device sees repo_a as a task-bearing session project.
        service._write(
            "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?)",
            ("j1", pa, "task", "Hello", "completed", json.dumps({"prompt": "hi"}), "{}", 1.0, 2.0),
        )

        access = service.companion
        access.config["enabled"] = True
        access.config["session_devices"] = ["session_only_phone"]

        # Session-only device (no project profiles granted).
        service._write(
            "INSERT INTO companion_devices(id,name,token_hash,profiles,permissions,created,expires,revoked,principal) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (
                "session_only_phone",
                "Session Phone",
                "hash_sess",
                json.dumps([]),
                json.dumps(["read", "tasks"]),
                1.0,
                9_999_999_999.0,
                None,
                "user@example.com",
            ),
        )
        sess_dev = service._all(
            "SELECT * FROM companion_devices WHERE id=?", ("session_only_phone",)
        )[0]

        # Session-only phone sees zero Superagents and is denied memory reads.
        assert remote_rpc.dispatch(access, sess_dev, "superagents.list", {}, None) == []
        with pytest.raises(PermissionError):
            remote_rpc.dispatch(
                access, sess_dev, "superagents.memory.list", {"agent_id": atlas["id"]}, None
            )

        # Project-granted phone sees sanitized companion metadata (no repo_path or sessions).
        prof_a = access.handle(
            "remote.profiles.save",
            {
                "project": pa,
                "name": "Proj A",
                "harness": "core",
                "provider": "openai",
                "model": "gpt-4o-mini",
                "local_only": False,
            },
        )
        service._write(
            "INSERT INTO companion_devices(id,name,token_hash,profiles,permissions,created,expires,revoked,principal) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (
                "granted_phone",
                "Granted Phone",
                "hash_grant",
                json.dumps([prof_a["id"]]),
                json.dumps(["read"]),
                1.0,
                9_999_999_999.0,
                None,
                "user@example.com",
            ),
        )
        grant_dev = service._all("SELECT * FROM companion_devices WHERE id=?", ("granted_phone",))[
            0
        ]
        listed = remote_rpc.dispatch(access, grant_dev, "superagents.list", {}, None)
        assert len(listed) == 1
        assert "repo_path" not in listed[0]
        assert listed[0]["repo_name"] == "sec-a"
        detail = remote_rpc.dispatch(
            access, grant_dev, "superagents.get", {"id": atlas["id"]}, None
        )
        assert "repo_path" not in detail
        assert "sessions" not in detail

        # Conflicting ID aliases are rejected instead of authorizing one and reading another.
        with pytest.raises(ValueError, match="Conflicting"):
            remote_rpc.dispatch(
                access,
                grant_dev,
                "superagents.memory.list",
                {"id": atlas["id"], "agent_id": beta["id"]},
                None,
            )
    finally:
        service.close()


def test_plain_session_detach_and_forget_after_correction_removes_shared_copy(tmp_path):
    repo = _init_git_repo(tmp_path / "detach-repo")
    service = DesktopService(tmp_path / "state")
    try:
        proj = service.dispatch("projects.open", {"path": str(repo)})["id"]
        atlas = service.dispatch("superagents.create", {"project": proj, "name": "Atlas"})
        nova = service.dispatch("superagents.create", {"project": proj, "name": "Nova"})

        # Bind conversation j_root -> Atlas.
        service._write(
            "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?)",
            (
                "j_root",
                proj,
                "task",
                "Initial",
                "completed",
                json.dumps({"superagent_id": atlas["id"]}),
                "{}",
                1.0,
                2.0,
            ),
        )
        service.superagents.record_turn_binding(
            job_id="j_root",
            project_id=proj,
            conversation_id="j_root",
            prepared={"agent": atlas},
        )
        # Inherit mode recovers Atlas; explicit detach returns None cleanly.
        assert (
            service.superagents.resolve_agent_for_task(proj, {"parent_id": "j_root"})["id"]
            == atlas["id"]
        )
        assert (
            service.superagents.resolve_agent_for_task(
                proj, {"parent_id": "j_root", "superagent_mode": "detach"}
            )
            is None
        )
        assert (
            service.superagents.resolve_agent_for_task(
                proj, {"parent_id": "j_root", "superagent_id": ""}
            )
            is None
        )

        # Switching to Nova updates the conversation mapping cleanly (INSERT OR REPLACE).
        service.superagents.record_turn_binding(
            job_id="j_root_2",
            project_id=proj,
            conversation_id="j_root",
            prepared={"agent": nova},
        )
        assert (
            service.superagents.resolve_agent_for_task(proj, {"parent_id": "j_root"})["id"]
            == nova["id"]
        )

        # Promote 30s -> correct to 60s -> forget 60s -> Nova sees NEITHER 30s nor 60s!
        old = service.dispatch(
            "superagents.memory.remember",
            {"agent_id": atlas["id"], "content": "Timeout is 30 seconds"},
        )["record"]
        service.dispatch(
            "superagents.memory.promote",
            {"agent_id": atlas["id"], "memory_id": old["id"], "expected_revision": 1},
        )
        corrected = service.dispatch(
            "superagents.memory.correct",
            {
                "agent_id": atlas["id"],
                "memory_id": old["id"],
                "expected_revision": 1,
                "content": "Timeout is 60 seconds",
            },
        )["record"]
        receipt = service.dispatch(
            "superagents.memory.forget",
            {"agent_id": atlas["id"], "memory_id": corrected["id"], "expected_revision": 2},
        )
        assert receipt["forgotten"] is True
        nova_list = service.dispatch("superagents.memory.list", {"agent_id": nova["id"]})["items"]
        assert not any("Timeout" in i["record"]["text"] for i in nova_list)
    finally:
        service.close()


def test_image_artifact_snapshot_is_immutable_after_workspace_edit(tmp_path):
    import base64
    from test_desktop_milestone2 import _make_png
    from superqode.desktop_service.artifacts import capture_job_artifacts

    repo = _init_git_repo(tmp_path / "img-snap")
    img_4 = _make_png(width=4, height=4)
    img_8 = _make_png(width=8, height=8)
    target = repo / "diagram.png"
    target.write_bytes(img_4)

    service = DesktopService(tmp_path / "state")
    try:
        proj = service.dispatch("projects.open", {"path": str(repo)})["id"]
        service._write(
            "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?)",
            (
                "j_img",
                proj,
                "task",
                "Draw",
                "completed",
                json.dumps({"cwd": str(repo)}),
                "{}",
                1.0,
                2.0,
            ),
        )
        service.append(
            "j_img",
            {
                "type": "harness_event",
                "data": {
                    "event": "tool_call",
                    "payload": {
                        "tool_call_id": "w1",
                        "tool_name": "write_file",
                        "args": {"path": "diagram.png"},
                    },
                },
            },
        )
        service.append(
            "j_img",
            {
                "type": "harness_event",
                "data": {
                    "event": "tool_result",
                    "payload": {
                        "tool_call_id": "w1",
                        "success": True,
                        "exit_code": 0,
                        "written": True,
                    },
                },
            },
        )
        arts = capture_job_artifacts(service, "j_img")
        assert len(arts) == 1
        assert arts[0]["width"] == 4

        # Overwrite the workspace file with an 8x8 image; artifact MUST still serve the 4x4 snapshot.
        target.write_bytes(img_8)
        loaded = service.dispatch("artifacts.read", {"id": arts[0]["id"]})
        assert loaded["width"] == 4
        assert base64.b64decode(loaded["data_base64"]) == img_4
    finally:
        service.close()


def test_imported_proposal_requires_explicit_accept_before_recall(tmp_path):
    from superqode.memory.specmem_core import SpecMemStore

    with SpecMemStore(tmp_path / "prop.sqlite3", repo_id="r") as store:
        store.remember("parseRetryAfter uses milliseconds", scope="agent", owner_id="a")
        bundle = store.export_portable(allowed_scopes=(("agent", "a"),))
        res = store.import_portable(bundle, target_scope="agent", target_owner="b", repo_id="r")
        assert res["imported_count"] == 1
        imported_id = res["imported_ids"][0]
        # Withheld from automatic recall until accepted.
        assert not store.recall("parseRetryAfter", allowed_scopes=(("agent", "b"),)).items
        # Explicit review & accept makes it recallable.
        accepted = store.accept_proposal(imported_id, allowed_scopes=(("agent", "b"),))
        assert accepted.status == "accepted"
        hits = store.recall("parseRetryAfter", allowed_scopes=(("agent", "b"),)).items
        assert len(hits) == 1 and hits[0].record.id == imported_id
