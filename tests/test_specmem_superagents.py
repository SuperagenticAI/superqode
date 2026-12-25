"""End-to-end verification for standalone SpecMem storage and Git-backed Superagents."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from superqode.desktop_service.conversations import with_handoff
from superqode.desktop_service.service import DesktopService
from superqode.memory import (
    EvidenceRef,
    RelationLink,
    RevisionConflictError,
    SpecMemCoreProvider,
    SpecMemStore,
    create_memory_provider,
)
from superqode.runtime.codex_host_tools import MemoryRemember, MemorySearch


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _init_git_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    _git(path, "config", "user.email", "test@superqode.dev")
    _git(path, "config", "user.name", "SuperQode Test")
    (path / "payment").mkdir(exist_ok=True)
    (path / "payment" / "schema.json").write_text(
        '{"version": 3, "retry_after_unit": "seconds"}\n', encoding="utf-8"
    )
    (path / "README.md").write_text("# Storefront\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-q", "-m", "initial v3 schema")
    return path


def test_specmem_store_incremental_persistence_exact_tokens_and_secure_forget(tmp_path):
    db_path = tmp_path / "specmem" / "repo.sqlite3"
    scopes = (("agent", "sa_atlas"),)

    store = SpecMemStore(db_path, repo_id="repo_1")
    try:
        caps = store.capabilities()
        assert caps["lancedb_free"] is True
        assert caps["secure_delete"] is True
        assert caps["local"] is True

        rec_a = store.remember(
            "parseHTTPResponse reads retry_after in seconds for API v2 clients.",
            scope="agent",
            owner_id="sa_atlas",
            kind="decision",
            source_key="evt:a",
            evidence=(
                EvidenceRef(
                    file_paths=("src/http/parser.py",),
                    symbols=("parseHTTPResponse", "retry_after"),
                ),
            ),
        )
        rec_b = store.remember(
            "Run checkout smoke tests with fixture generator before merging.",
            scope="agent",
            owner_id="sa_atlas",
            kind="procedure",
            source_key="evt:b",
            links=(RelationLink(target_id=rec_a.id, relation="derived_from"),),
        )
        assert rec_a is not None and rec_b is not None

        # Idempotent replay on source_key must not duplicate.
        replay_b = store.remember(
            "Run checkout smoke tests with fixture generator before merging.",
            scope="agent",
            owner_id="sa_atlas",
            kind="procedure",
            source_key="evt:b",
        )
        assert replay_b is not None and replay_b.id == rec_b.id
        assert store.count_records(allowed_scopes=scopes) == 2
    finally:
        store.close()

    # Reopen from disk and confirm incremental batch A + B both survived.
    with SpecMemStore(db_path, repo_id="repo_1") as reopened:
        assert reopened.count_records(allowed_scopes=scopes) == 2
        for term in ("parseHTTPResponse", "HTTP", "retry_after", "retry", "v2"):
            hit = reopened.recall(term, allowed_scopes=scopes, limit=3)
            assert any(item.record.id == rec_a.id for item in hit.items), f"missed {term}"

        # Export before forgetting so we can verify anti-resurrection on re-import.
        exported = reopened.export_portable(allowed_scopes=scopes)
        assert exported["record_count"] == 2

        # Reject invalid / ambiguous forget inputs without mutating state.
        for bad in ("", "   ", "mem_", "missing"):
            receipt = reopened.forget(bad, allowed_scopes=scopes)
            assert receipt.forgotten is False
        assert reopened.count_records(allowed_scopes=scopes) == 2

        # Forget rec_a -> removes rec_a AND its derived_from child rec_b.
        secret_token = "parseHTTPResponse"
        receipt = reopened.forget(rec_a.id, allowed_scopes=scopes, suppress=True)
        assert receipt.forgotten is True
        assert set(receipt.removed_ids) == {rec_a.id, rec_b.id}
        assert reopened.count_records(allowed_scopes=scopes) == 0
        assert reopened.recall("parseHTTPResponse", allowed_scopes=scopes).items == ()

        # Replaying suppressed source_key must NOT resurrect forgotten memory.
        assert (
            reopened.remember(
                "parseHTTPResponse reads retry_after in seconds for API v2 clients.",
                scope="agent",
                owner_id="sa_atlas",
                source_key="evt:a",
            )
            is None
        )

    # Confirm forgotten text is not retained in the on-disk SQLite file (secure_delete=ON).
    raw_bytes = db_path.read_bytes()
    assert secret_token.encode("utf-8") not in raw_bytes


def test_specmem_core_provider_adapter(tmp_path):
    provider = create_memory_provider(
        "specmem-core",
        project_root=tmp_path,
        path=tmp_path / "provider.sqlite3",
    )
    assert isinstance(provider, SpecMemCoreProvider)
    try:
        rec = provider.remember("Always run pytest -q before release.", tags=("release",))
        assert provider.status().record_count == 1
        hits = provider.search("pytest release")
        assert hits and hits[0].record.id == rec.id
        assert provider.forget(rec.id) is True
        assert provider.search("pytest release") == []
    finally:
        provider.close()


def test_superagent_requires_git_and_never_writes_into_repo(tmp_path):
    non_git = tmp_path / "plain-folder"
    non_git.mkdir()
    git_repo = _init_git_repo(tmp_path / "storefront")
    state = tmp_path / "state"

    service = DesktopService(state)
    try:
        plain_proj = service.dispatch("projects.open", {"path": str(non_git)})["id"]
        with pytest.raises(ValueError, match="Git repository"):
            service.dispatch("superagents.create", {"project": plain_proj, "name": "NoGit"})
        assert not (non_git / ".git").exists()

        git_proj = service.dispatch("projects.open", {"path": str(git_repo)})["id"]
        atlas = service.dispatch(
            "superagents.create",
            {"project": git_proj, "name": "Atlas", "role": "Checkout engineer"},
        )
        assert atlas["memory_provider"] == "specmem"
        assert atlas["memory_enabled"] is True
        assert atlas["native_cli_memory"] == "inherit"

        saved = service.dispatch(
            "superagents.memory.remember",
            {
                "agent_id": atlas["id"],
                "content": "Checkout timeout uses retry_after in seconds.",
                "file_paths": ["payment/schema.json"],
                "symbols": ["retry_after"],
                "check_command": "pytest tests/test_checkout.py",
            },
        )
        assert saved["record"] is not None
        # Memory DB lives under state root outside the repository.
        assert _git(git_repo, "status", "--porcelain") == ""
        assert (state / "specmem" / "repos" / f"{atlas['repo_id']}.sqlite3").is_file()
    finally:
        service.close()


def test_superagent_survives_restart_branch_staleness_isolation_and_forget(tmp_path):
    git_repo = _init_git_repo(tmp_path / "storefront")
    other_clone = _init_git_repo(tmp_path / "storefront-clone")
    worktree_dir = tmp_path / "storefront-wt"
    _git(git_repo, "branch", "release/v2")
    _git(git_repo, "worktree", "add", "-q", str(worktree_dir), "release/v2")
    (worktree_dir / "payment" / "schema.json").write_text(
        '{"version": 2, "retry_after_unit": "milliseconds"}\n', encoding="utf-8"
    )
    _git(worktree_dir, "add", "payment/schema.json")
    _git(worktree_dir, "commit", "-q", "-m", "v2 milliseconds schema")

    state = tmp_path / "state"

    # Session 1: Create Atlas and Iris in the SAME Git repo, save memories, then restart service.
    service = DesktopService(state)
    try:
        main_proj = service.dispatch("projects.open", {"path": str(git_repo)})["id"]
        wt_proj = service.dispatch("projects.open", {"path": str(worktree_dir)})["id"]
        clone_proj = service.dispatch("projects.open", {"path": str(other_clone)})["id"]

        atlas = service.dispatch("superagents.create", {"project": main_proj, "name": "Atlas"})
        iris = service.dispatch("superagents.create", {"project": main_proj, "name": "Iris"})
        assert atlas["repo_id"] == iris["repo_id"]

        saved = service.dispatch(
            "superagents.memory.remember",
            {
                "agent_id": atlas["id"],
                "content": "Use retry_after in seconds for payment timeout backoff.",
                "kind": "decision",
                "scope": "agent",
                "file_paths": ["payment/schema.json"],
                "symbols": ["retry_after"],
                "check_command": "pytest tests/test_checkout.py",
                "source_key": "decision:retry-seconds",
            },
        )["record"]
        mem_id = saved["id"]

        # Shared repo-level memory is visible to both Atlas and Iris.
        shared = service.dispatch(
            "superagents.memory.remember",
            {
                "agent_id": atlas["id"],
                "content": "Run payment fixtures before checkout integration tests.",
                "kind": "procedure",
                "scope": "repo",
            },
        )["record"]

        # Sibling isolation: Iris cannot see, inspect, count, correct, or forget Atlas's private memory.
        iris_recall = service.dispatch(
            "superagents.memory.recall",
            {"agent_id": iris["id"], "query": "retry_after seconds"},
        )
        assert all(item["record"]["id"] != mem_id for item in iris_recall["items"])
        assert (
            service.dispatch(
                "superagents.memory.inspect",
                {"agent_id": iris["id"], "memory_id": mem_id},
            )
            is None
        )
        assert (
            service.dispatch(
                "superagents.memory.forget",
                {"agent_id": iris["id"], "memory_id": mem_id},
            )["forgotten"]
            is False
        )
        # Iris CAN see the explicit repo-scoped procedure.
        iris_shared = service.dispatch(
            "superagents.memory.recall",
            {"agent_id": iris["id"], "query": "payment fixtures"},
        )
        assert any(item["record"]["id"] == shared["id"] for item in iris_shared["items"])

        # Separate clone cannot hijack Atlas's repo identity.
        with pytest.raises(PermissionError):
            service.superagents.prepare_turn_context(
                clone_proj, {"superagent_id": atlas["id"], "prompt": "check retry_after"}
            )
    finally:
        service.close()

    # Session 2: Fresh DesktopService restart! Verify memory survives, detects staleness, corrects & forgets.
    restarted = DesktopService(state)
    try:
        main_proj = restarted.dispatch("projects.open", {"path": str(git_repo)})["id"]
        wt_proj = restarted.dispatch("projects.open", {"path": str(worktree_dir)})["id"]

        loaded = restarted.dispatch("superagents.get", {"id": atlas["id"]})
        assert loaded["name"] == "Atlas"

        # Unrelated commit on main keeps payment/schema.json blob identical -> STILL current!
        (git_repo / "README.md").write_text("# Storefront updated\n", encoding="utf-8")
        _git(git_repo, "add", "README.md")
        _git(git_repo, "commit", "-q", "-m", "docs only")

        on_main = restarted.dispatch(
            "superagents.memory.recall",
            {"agent_id": atlas["id"], "project": main_proj, "query": "retry_after timeout"},
        )
        assert len(on_main["items"]) == 1
        assert on_main["items"][0]["record"]["id"] == mem_id
        assert on_main["items"][0]["applicability"] == "current"

        # Sibling worktree on release/v2 changed payment/schema.json -> withheld as STALE!
        on_v2 = restarted.dispatch(
            "superagents.memory.recall",
            {"agent_id": atlas["id"], "project": wt_proj, "query": "retry_after timeout"},
        )
        assert on_v2["items"] == []
        assert len(on_v2["stale"]) == 1
        assert on_v2["stale"][0]["record"]["id"] == mem_id
        assert on_v2["stale"][0]["applicability"] == "stale"

        # Historical query still surfaces it on demand.
        historical = restarted.dispatch(
            "superagents.memory.recall",
            {
                "agent_id": atlas["id"],
                "project": wt_proj,
                "query": "retry_after timeout",
                "include_stale": True,
            },
        )
        assert any(item["record"]["id"] == mem_id for item in historical["items"])

        # Dirty working-tree edit on main immediately invalidates applicability.
        (git_repo / "payment" / "schema.json").write_text(
            '{"version": 4, "retry_after_unit": "iso8601"}\n', encoding="utf-8"
        )
        on_dirty = restarted.dispatch(
            "superagents.memory.recall",
            {"agent_id": atlas["id"], "project": main_proj, "query": "retry_after timeout"},
        )
        assert on_dirty["items"] == []
        assert len(on_dirty["stale"]) == 1
        _git(git_repo, "checkout", "--", "payment/schema.json")

        # Revision-checked correction: succeeds at rev 1, rejects already-superseded rev 1
        # AND rejects stale expected_revision against rev 2.
        corrected = restarted.dispatch(
            "superagents.memory.correct",
            {
                "agent_id": atlas["id"],
                "memory_id": mem_id,
                "expected_revision": 1,
                "content": "Use retry_after in integer seconds (capped at 60s) for checkout backoff.",
                "reason": "Clarified cap",
            },
        )["record"]
        assert corrected["revision"] == 2
        with pytest.raises(RevisionConflictError):
            restarted.dispatch(
                "superagents.memory.correct",
                {
                    "agent_id": atlas["id"],
                    "memory_id": mem_id,
                    "expected_revision": 1,
                    "content": "stale overwrite of superseded record",
                },
            )
        with pytest.raises(RevisionConflictError):
            restarted.dispatch(
                "superagents.memory.correct",
                {
                    "agent_id": atlas["id"],
                    "memory_id": corrected["id"],
                    "expected_revision": 1,
                    "content": "stale overwrite against rev 2",
                },
            )

        # Forget the corrected record and confirm it disappears even after another restart.
        receipt = restarted.dispatch(
            "superagents.memory.forget",
            {"agent_id": atlas["id"], "memory_id": corrected["id"], "expected_revision": 2},
        )
        assert receipt["forgotten"] is True
        after_forget = restarted.dispatch(
            "superagents.memory.recall",
            {"agent_id": atlas["id"], "project": main_proj, "query": "retry_after"},
        )
        assert after_forget["items"] == []

        # Turning memory OFF persists and blocks reads & writes.
        restarted.dispatch(
            "superagents.update",
            {"id": atlas["id"], "memory_provider": "off", "memory_enabled": False},
        )
        with pytest.raises(ValueError, match="turned off"):
            restarted.dispatch(
                "superagents.memory.remember",
                {"agent_id": atlas["id"], "content": "should fail"},
            )
        prepared_off = restarted.superagents.prepare_turn_context(
            main_proj, {"superagent_id": atlas["id"], "prompt": "payment fixtures"}
        )
        assert prepared_off["memory_active"] is False
        assert prepared_off["envelope"] is None
        assert prepared_off["worker_env"]["SUPERQODE_MEMORY_ENABLED"] == "0"
    finally:
        restarted.close()


def test_slash_commands_handoff_isolation_and_strict_check_observation(tmp_path):
    git_repo = _init_git_repo(tmp_path / "storefront")
    service = DesktopService(tmp_path / "state")
    try:
        proj = service.dispatch("projects.open", {"path": str(git_repo)})["id"]
        atlas = service.dispatch("superagents.create", {"project": proj, "name": "Atlas"})
        service.dispatch(
            "superagents.memory.remember",
            {
                "agent_id": atlas["id"],
                "content": "Checkout timeout uses retry_after in seconds.",
                "symbols": ["retry_after"],
            },
        )

        # Normal prompt gets bounded memory envelope without mutating original prompt.
        prepared = service.superagents.prepare_turn_context(
            proj, {"superagent_id": atlas["id"], "prompt": "Fix retry_after timeout"}
        )
        assert prepared["envelope"] is not None
        worker_req = with_handoff(
            {"prompt": "Fix retry_after timeout", "_superagent_memory": prepared["envelope"]}
        )
        assert "<superqode_memory>" in worker_req["prompt"]
        assert worker_req["prompt"].endswith("Current user request:\nFix retry_after timeout")

        # Slash commands (/review, /model) are preserved verbatim.
        slash_prep = service.superagents.prepare_turn_context(
            proj, {"superagent_id": atlas["id"], "prompt": "/review retry_after"}
        )
        assert slash_prep["envelope"] is None
        slash_req = with_handoff(
            {"prompt": "/review main", "_superagent_memory": prepared["envelope"]}
        )
        assert slash_req["prompt"] == "/review main"

        # Strictly verified observation: int exit_code==0 recorded, missing exit_code ignored,
        # prose-only claim ignored, cancelled job ignored.
        job_id = "job_verified_1"
        service._write(
            "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?)",
            (
                job_id,
                proj,
                "task",
                "Run tests",
                "completed",
                json.dumps({"superagent_id": atlas["id"], "cwd": str(git_repo), "prompt": "test"}),
                json.dumps({"ok": True}),
                1.0,
                2.0,
            ),
        )
        service.append(
            job_id,
            {
                "type": "harness_event",
                "data": {
                    "event": "tool_call",
                    "payload": {
                        "tool_call_id": "c1",
                        "args": {"command": "pytest tests/test_checkout.py"},
                    },
                },
            },
        )
        # Missing exit_code (None) MUST NOT be recorded as a verified pass.
        service.append(
            job_id,
            {
                "type": "harness_event",
                "data": {
                    "event": "tool_result",
                    "payload": {"tool_call_id": "c1", "exit_code": None, "success": True},
                },
            },
        )
        # Explicit integer exit_code=0 IS recorded.
        service.append(
            job_id,
            {
                "type": "harness_event",
                "data": {
                    "event": "tool_result",
                    "payload": {"tool_call_id": "c1", "exit_code": 0, "success": True},
                },
            },
        )
        # Assistant prose alone MUST NOT be recorded.
        service.append(
            job_id,
            {"type": "answer", "data": {"text": "All 99 unit tests passed!"}},
        )

        observed = service.superagents.observe_completed_job(job_id)
        assert len(observed) == 1
        # Replay is idempotent.
        assert service.superagents.observe_completed_job(job_id) == observed

        inspected = service.dispatch(
            "superagents.memory.inspect",
            {"agent_id": atlas["id"], "memory_id": observed[0]},
        )
        assert inspected["record"]["kind"] == "check_result"
        assert inspected["record"]["verification"] == "observed"
        assert inspected["record"]["evidence"][0]["exit_code"] == 0
    finally:
        service.close()


def test_codex_host_tools_route_to_scoped_specmem_and_respect_off(tmp_path, monkeypatch):
    git_repo = _init_git_repo(tmp_path / "storefront")
    db_path = tmp_path / "specmem.sqlite3"
    with SpecMemStore(db_path, repo_id="repo_1") as store:
        store.remember(
            "Atlas private secret decision about retry_after.",
            scope="agent",
            owner_id="sa_atlas",
            evidence=(EvidenceRef(symbols=("retry_after",)),),
        )
        store.remember(
            "Iris private note about retry_after.",
            scope="agent",
            owner_id="sa_iris",
            evidence=(EvidenceRef(symbols=("retry_after",)),),
        )

    ctx = SimpleNamespace(working_directory=git_repo)
    monkeypatch.setenv("SUPERQODE_SUPERAGENT_ID", "sa_atlas")
    monkeypatch.setenv("SUPERQODE_SUPERAGENT_REPO_ID", "repo_1")
    monkeypatch.setenv("SUPERQODE_SPECMEM_DB", str(db_path))
    monkeypatch.setenv("SUPERQODE_SUPERAGENT_SCOPES", json.dumps([["agent", "sa_atlas"]]))
    monkeypatch.setenv("SUPERQODE_MEMORY_ENABLED", "1")

    res = asyncio.run(MemorySearch().execute({"query": "retry_after"}, ctx))
    hits = json.loads(res.output)
    assert len(hits) == 1
    assert "Atlas private" in hits[0]["record"]["text"]

    write_res = asyncio.run(MemoryRemember().execute({"content": "Proposed check note"}, ctx))
    assert write_res.success is True
    created = json.loads(write_res.output)
    assert created["status"] == "proposed"
    assert created["owner_id"] == "sa_atlas"

    # When memory is OFF, search returns [] and remember is rejected.
    monkeypatch.setenv("SUPERQODE_MEMORY_ENABLED", "0")
    off_search = asyncio.run(MemorySearch().execute({"query": "retry_after"}, ctx))
    assert json.loads(off_search.output) == []
    off_write = asyncio.run(MemoryRemember().execute({"content": "nope"}, ctx))
    assert off_write.success is False


def test_create_superagent_from_session_and_companion_scope_isolation(tmp_path):
    from superqode.desktop_service import remote_rpc

    repo_a = _init_git_repo(tmp_path / "repo_a")
    repo_b = _init_git_repo(tmp_path / "repo_b")
    service = DesktopService(tmp_path / "state")
    try:
        proj_a = service.dispatch("projects.open", {"path": str(repo_a)})["id"]
        proj_b = service.dispatch("projects.open", {"path": str(repo_b)})["id"]

        # Seed a completed Git session and create a Superagent from it.
        service._write(
            "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?)",
            (
                "sess_root_1",
                proj_a,
                "task",
                "Fix checkout timeout",
                "completed",
                json.dumps(
                    {
                        "harness": "connection:codex",
                        "provider": "agent",
                        "model": "",
                        "prompt": "Fix checkout timeout",
                    }
                ),
                json.dumps({"ok": True}),
                1.0,
                2.0,
            ),
        )
        atlas = service.dispatch(
            "superagents.create",
            {"session_id": "sess_root_1", "name": "Atlas"},
        )
        assert atlas["project_id"] == proj_a
        assert atlas["preferred_harness"] == "connection:codex"
        assert atlas["sessions"][0]["conversation_id"] == "sess_root_1"
        roster = service.dispatch("superagents.list", {"include_sessions": True})
        assert roster[0]["conversation_ids"] == ["sess_root_1"]
        assert "conversation_ids" not in service.dispatch("superagents.list", {})[0]
        scoped = service.superagents.list({"include_sessions": True}, allowed_projects={proj_a})
        assert "conversation_ids" not in scoped[0]

        mem = service.dispatch(
            "superagents.memory.remember",
            {
                "agent_id": atlas["id"],
                "content": "Private repo_a retry_after rule.",
                "symbols": ["retry_after"],
            },
        )["record"]

        # Pair two companion devices with distinct project grants.
        access = service.companion
        access.config["enabled"] = True
        prof_a = access.handle(
            "remote.profiles.save",
            {
                "project": proj_a,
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
                "project": proj_b,
                "name": "Repo B",
                "harness": "core",
                "provider": "openai",
                "model": "gpt-4o-mini",
                "local_only": False,
            },
        )

        def register_device(dev_id: str, profile_id: str):
            service._write(
                "INSERT INTO companion_devices(id,name,token_hash,profiles,permissions,created,expires,revoked,principal) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    dev_id,
                    dev_id,
                    "hash_" + dev_id,
                    json.dumps([profile_id]),
                    json.dumps(["read", "tasks", "superagents"]),
                    1.0,
                    9_999_999_999.0,
                    None,
                    "user@example.com",
                ),
            )
            return service._all("SELECT * FROM companion_devices WHERE id=?", (dev_id,))[0]

        phone_a = register_device("phone_a", prof_a["id"])
        phone_b = register_device("phone_b", prof_b["id"])

        # Phone B (only granted repo_b) sees zero agents and is denied inspect/forget on Atlas.
        assert remote_rpc.dispatch(access, phone_b, "superagents.list", {}, None) == []
        with pytest.raises(PermissionError):
            remote_rpc.dispatch(
                access,
                phone_b,
                "superagents.memory.inspect",
                {"agent_id": atlas["id"], "memory_id": mem["id"]},
                None,
            )
        with pytest.raises(PermissionError):
            remote_rpc.dispatch(
                access,
                phone_b,
                "superagents.memory.forget",
                {"agent_id": atlas["id"], "memory_id": mem["id"]},
                "idem-unauth-1",
            )

        # Phone A (granted repo_a) can list, inspect, and idempotently forget Atlas's memory.
        listed_a = remote_rpc.dispatch(access, phone_a, "superagents.list", {}, None)
        assert len(listed_a) == 1 and listed_a[0]["id"] == atlas["id"]
        inspected_a = remote_rpc.dispatch(
            access,
            phone_a,
            "superagents.memory.inspect",
            {"agent_id": atlas["id"], "memory_id": mem["id"]},
            None,
        )
        assert inspected_a is not None and inspected_a["record"]["id"] == mem["id"]

        first_forget = remote_rpc.dispatch(
            access,
            phone_a,
            "superagents.memory.forget",
            {"agent_id": atlas["id"], "memory_id": mem["id"], "expected_revision": 1},
            "idem-forget-1",
        )
        assert first_forget["forgotten"] is True
        # Replaying the exact same idempotency key returns the cached receipt cleanly.
        replay_forget = remote_rpc.dispatch(
            access,
            phone_a,
            "superagents.memory.forget",
            {"agent_id": atlas["id"], "memory_id": mem["id"], "expected_revision": 1},
            "idem-forget-1",
        )
        assert replay_forget == first_forget
    finally:
        service.close()


def test_reminders_suppressed_for_superagent_and_portable_import_does_not_resurrect(
    tmp_path, monkeypatch
):
    from superqode.agent.reminders import _memory_recall_reminder
    from superqode.memory import LocalAgentMemoryProvider

    local_mem = LocalAgentMemoryProvider(tmp_path)
    local_mem.remember("Prefer pnpm in this repo.")
    monkeypatch.setenv("SUPERQODE_AUTO_RECALL", "1")
    monkeypatch.setenv("SUPERQODE_SUPERAGENT_ID", "sa_atlas")
    assert _memory_recall_reminder(tmp_path, "Should we run pnpm install?", {}) == ""

    monkeypatch.delenv("SUPERQODE_SUPERAGENT_ID", raising=False)
    monkeypatch.setenv("SUPERQODE_MEMORY_ENABLED", "0")
    assert _memory_recall_reminder(tmp_path, "Should we run pnpm install?", {}) == ""

    # Portable export -> forget -> re-import must not resurrect the forgotten record.
    with SpecMemStore(tmp_path / "portable.sqlite3", repo_id="repo_p") as store:
        scopes = (("agent", "sa_1"),)
        rec = store.remember(
            "Use exponential backoff with jitter.",
            scope="agent",
            owner_id="sa_1",
            source_key="k:backoff",
        )
        assert rec is not None
        bundle = store.export_portable(allowed_scopes=scopes)
        assert store.forget(rec.id, allowed_scopes=scopes, suppress=True).forgotten is True
        reimported = store.import_portable(bundle, target_scope="agent", target_owner="sa_1")
        assert reimported["imported_count"] == 0
        assert reimported["skipped_suppressed"] == 1
        assert store.count_records(allowed_scopes=scopes) == 0


def test_grok_and_antigravity_tool_result_exit_code_extraction(monkeypatch):
    from superqode.runtime.vendor_cli import parse_grok_event
    from superqode.runtime import antigravity_cli

    # Event parsing is offline and does not require the vendor executable.
    monkeypatch.setattr(antigravity_cli, "agy_binary", lambda: "/fixture/agy")
    # Grok: explicit integer exit_code and command preserved on tool_result.
    grok_events = parse_grok_event(
        {
            "type": "tool_call_update",
            "status": "completed",
            "toolName": "Bash",
            "toolCallId": "call_1",
            "rawInput": {"command": "pytest -q tests/test_payments.py"},
            "rawOutput": {"exit_code": 0, "stdout": "4 passed in 0.2s"},
        }
    )
    assert len(grok_events) == 1
    assert grok_events[0].type == "tool_result"
    assert grok_events[0].data["exit_code"] == 0
    assert grok_events[0].data["command"] == "pytest -q tests/test_payments.py"
    assert grok_events[0].data["success"] is True

    # Grok: missing exit_code stays None (never fabricated as 0).
    grok_missing = parse_grok_event(
        {
            "type": "tool_call_update",
            "status": "completed",
            "toolName": "Bash",
            "toolCallId": "call_2",
            "rawInput": {"command": "pytest -q"},
            "rawOutput": "Looks good!",
        }
    )
    assert len(grok_missing) == 1
    assert grok_missing[0].data["exit_code"] is None

    # Antigravity: structured exit_code / command on step_update tool_result, never fabricating on missing.
    from superqode.agent.loop import AgentConfig

    agy = antigravity_cli.AntigravityCLIRuntime(
        config=AgentConfig(provider="google", model="gemini-3-pro", working_directory=Path("."))
    )
    state = {
        "seen_tools": set(),
        "emitted_request": False,
        "saw_text_delta": False,
        "completed": False,
    }
    events_ok, _ = agy._parse_stream_line(
        json.dumps(
            {
                "event": "step_update",
                "step_update": {
                    "step_type": "tool",
                    "state": "DONE",
                    "step_index": 1,
                    "tool_name": "run_command",
                    "tool_call_id": "agy_1",
                    "tool_info": {
                        "parameters": {"CommandLine": "pytest -q tests/test_billing.py"},
                        "output": {"exitCode": 0, "stdout": "3 passed"},
                    },
                },
            }
        ),
        state,
    )
    tool_results_ok = [e for e in events_ok if e.type == "tool_result"]
    assert len(tool_results_ok) == 1
    assert tool_results_ok[0].data["exit_code"] == 0
    assert tool_results_ok[0].data["command"] == "pytest -q tests/test_billing.py"
    assert tool_results_ok[0].data["success"] is True

    events_missing, _ = agy._parse_stream_line(
        json.dumps(
            {
                "event": "step_update",
                "step_update": {
                    "step_type": "tool",
                    "state": "DONE",
                    "step_index": 2,
                    "tool_name": "run_command",
                    "tool_call_id": "agy_2",
                    "tool_info": {
                        "parameters": {"CommandLine": "pytest -q"},
                        "output": {"stdout": "All tests passed!", "exit_code": True},
                    },
                },
            }
        ),
        state,
    )
    tool_results_missing = [e for e in events_missing if e.type == "tool_result"]
    assert len(tool_results_missing) == 1
    assert tool_results_missing[0].data["exit_code"] is None


def test_cross_repo_superagent_consultation_read_only_and_device_scoped(tmp_path):
    repo_a = _init_git_repo(tmp_path / "repo-a")
    repo_b = _init_git_repo(tmp_path / "repo-b")
    service = DesktopService(tmp_path / "state")
    try:
        proj_a = service.dispatch("projects.open", {"path": str(repo_a)})["id"]
        proj_b = service.dispatch("projects.open", {"path": str(repo_b)})["id"]
        agent_a = service.dispatch("superagents.create", {"project": proj_a, "name": "Frontend"})
        agent_b = service.dispatch("superagents.create", {"project": proj_b, "name": "BillingAPI"})

        # Private agent-scoped memory MUST NOT leak via cross-repo consultation.
        service.dispatch(
            "superagents.memory.remember",
            {
                "agent_id": agent_b["id"],
                "scope": "agent",
                "content": "Private local billing scratch secret token_xyz.",
                "symbols": ["token_xyz"],
            },
        )
        # Shared repo-scoped memory IS consultable read-only across repos.
        service.dispatch(
            "superagents.memory.remember",
            {
                "agent_id": agent_b["id"],
                "scope": "repo",
                "content": "Billing webhooks require HMAC-SHA256 header X-Billing-Sig.",
                "symbols": ["X-Billing-Sig"],
            },
        )

        # Private memory stays hidden from cross-repo consultation.
        private_consult = service.dispatch(
            "superagents.consult",
            {
                "target_agent_id": agent_b["id"],
                "requester_agent_id": agent_a["id"],
                "query": "token_xyz private scratch",
            },
        )
        assert private_consult["items"] == []

        # Read-only consultation from Frontend -> BillingAPI returns shared repo evidence with provenance.
        consult = service.dispatch(
            "superagents.consult",
            {
                "target_agent_id": agent_b["id"],
                "requester_agent_id": agent_a["id"],
                "query": "X-Billing-Sig webhook signature",
            },
        )
        assert consult["read_only"] is True
        assert consult["consulted_agent_id"] == agent_b["id"]
        assert consult["consulted_agent_name"] == "BillingAPI"
        assert len(consult["items"]) == 1
        assert "X-Billing-Sig" in consult["brief"]

        # Neither store was copied or mutated.
        assert (
            service.dispatch("superagents.memory.list", {"agent_id": agent_a["id"]})["items"] == []
        )
        assert (
            len(service.dispatch("superagents.memory.list", {"agent_id": agent_b["id"]})["items"])
            == 2
        )

        # Self-consultation rejected.
        with pytest.raises(ValueError, match="different Superagent"):
            service.dispatch(
                "superagents.consult",
                {
                    "target_agent_id": agent_b["id"],
                    "requester_agent_id": agent_b["id"],
                    "query": "webhook",
                },
            )

        # Remote companion device authorized only for repo_a cannot consult repo_b.
        from superqode.desktop_service import remote_rpc

        access = service.companion
        access.config["enabled"] = True
        prof_a = access.handle(
            "remote.profiles.save",
            {
                "project": proj_a,
                "name": "Repo A",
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
                "dev_a",
                "Phone A",
                "hash_a",
                json.dumps([prof_a["id"]]),
                json.dumps(["read", "tasks"]),
                1.0,
                9_999_999_999.0,
                None,
                "user@example.com",
            ),
        )
        device_a = service._all("SELECT * FROM companion_devices WHERE id=?", ("dev_a",))[0]
        with pytest.raises(PermissionError):
            remote_rpc.dispatch(
                access,
                device_a,
                "superagents.consult",
                {"target_agent_id": agent_b["id"], "query": "X-Billing-Sig"},
                None,
            )
    finally:
        service.close()


def test_specmem_consolidation_deduplication_synthesis_and_anti_resurrection(tmp_path):
    git_repo = _init_git_repo(tmp_path / "repo-consolidate")
    service = DesktopService(tmp_path / "state")
    try:
        proj = service.dispatch("projects.open", {"path": str(git_repo)})["id"]
        agent = service.dispatch("superagents.create", {"project": proj, "name": "Ops"})
        store = service.superagents.store_for_repo(agent["repo_id"])
        scopes = (("agent", agent["id"]), ("repo", agent["repo_id"]))

        # Two repeated verified check observations for the same command + exit_code=0.
        r1 = store.observe(
            "Check `pytest -q tests/test_api.py` passed.",
            scope="agent",
            owner_id=agent["id"],
            repo_id=agent["repo_id"],
            source_key="job:1:seq:1",
            kind="check_result",
            verification="observed",
            evidence=(EvidenceRef(check_command="pytest -q tests/test_api.py", exit_code=0),),
        )
        r2 = store.observe(
            "Check `pytest -q tests/test_api.py` passed.",
            scope="agent",
            owner_id=agent["id"],
            repo_id=agent["repo_id"],
            source_key="job:2:seq:1",
            kind="check_result",
            verification="observed",
            evidence=(EvidenceRef(check_command="pytest -q tests/test_api.py", exit_code=0),),
        )
        assert r1 is not None and r2 is not None

        report = service.dispatch("superagents.memory.consolidate", {"agent_id": agent["id"]})
        assert report["enabled"] is True
        assert report["merged_count"] == 1
        assert report["active_count"] == 1

        # Grounded synthesis over two active decisions preserves lineage and respects suppression.
        d1 = service.dispatch(
            "superagents.memory.remember",
            {"agent_id": agent["id"], "content": "Always pass --frozen-lockfile in CI."},
        )["record"]
        d2 = service.dispatch(
            "superagents.memory.remember",
            {"agent_id": agent["id"], "content": "Use Node 22 LTS for frontend builds."},
        )["record"]

        synth = service.dispatch(
            "superagents.memory.consolidate",
            {
                "agent_id": agent["id"],
                "synthesized_text": "CI builds use Node 22 LTS with --frozen-lockfile.",
                "source_ids": [d1["id"], d2["id"]],
                "synthesis_provider": "apple-foundation-models",
            },
        )
        assert synth["merged_count"] == 2
        created_id = synth["created_id"]
        assert created_id

        # Forgetting the synthesized record removes it and suppresses re-synthesis of the same text.
        forgotten = service.dispatch(
            "superagents.memory.forget",
            {"agent_id": agent["id"], "memory_id": created_id, "suppress": True},
        )
        assert forgotten["forgotten"] is True

        # Trying to synthesize the exact same suppressed text is blocked cleanly.
        d3 = service.dispatch(
            "superagents.memory.remember",
            {"agent_id": agent["id"], "content": "CI note A"},
        )["record"]
        d4 = service.dispatch(
            "superagents.memory.remember",
            {"agent_id": agent["id"], "content": "CI note B"},
        )["record"]
        blocked = service.dispatch(
            "superagents.memory.consolidate",
            {
                "agent_id": agent["id"],
                "synthesized_text": "CI builds use Node 22 LTS with --frozen-lockfile.",
                "source_ids": [d3["id"], d4["id"]],
            },
        )
        assert blocked["merged_count"] == 0
        assert blocked.get("skipped_suppressed") is True
    finally:
        service.close()


def test_superagent_avatar_sync_validation_and_legacy_migration(tmp_path):
    """Avatar choice is stored service-side so Mac and iPhone show the same face."""
    import sqlite3

    git_repo = _init_git_repo(tmp_path / "storefront")
    state = tmp_path / "state"
    service = DesktopService(state)
    try:
        proj = service.dispatch("projects.open", {"path": str(git_repo)})["id"]
        agent = service.dispatch(
            "superagents.create",
            {"project": proj, "name": "Atlas", "avatar": "robot-07"},
        )
        assert agent["avatar"] == "robot-07"
        listed = service.dispatch("superagents.list", {})
        assert next(a for a in listed if a["id"] == agent["id"])["avatar"] == "robot-07"

        updated = service.dispatch("superagents.update", {"id": agent["id"], "avatar": "robot-12"})
        assert updated["avatar"] == "robot-12"
        # Updates without an avatar key preserve the stored choice.
        renamed = service.dispatch("superagents.update", {"id": agent["id"], "name": "Atlas II"})
        assert renamed["avatar"] == "robot-12"
        with pytest.raises(ValueError, match="avatar"):
            service.dispatch("superagents.update", {"id": agent["id"], "avatar": "robot-99"})
        with pytest.raises(ValueError, match="avatar"):
            service.dispatch("superagents.create", {"project": proj, "avatar": "not-a-mark"})
        # Empty avatar means each device uses the deterministic fallback.
        cleared = service.dispatch("superagents.update", {"id": agent["id"], "avatar": ""})
        assert cleared["avatar"] == ""
    finally:
        service.close()

    # A database written before avatar sync gains the column on next open.
    db = sqlite3.connect(state / "desktop.sqlite")
    try:
        db.execute("ALTER TABLE superagents DROP COLUMN avatar")
        db.commit()
    finally:
        db.close()
    reopened = DesktopService(state)
    try:
        rows = reopened.dispatch("superagents.list", {})
        assert rows and all(row["avatar"] == "" for row in rows)
    finally:
        reopened.close()


def test_companion_create_update_delete_superagents_with_scope_and_permission_gates(tmp_path):
    """iPhone management: create/update under tasks, delete under approve, scoped to shared projects."""
    from superqode.desktop_service import remote_rpc

    repo_a = _init_git_repo(tmp_path / "repo_a")
    repo_b = _init_git_repo(tmp_path / "repo_b")
    service = DesktopService(tmp_path / "state")
    try:
        proj_a = service.dispatch("projects.open", {"path": str(repo_a)})["id"]
        proj_b = service.dispatch("projects.open", {"path": str(repo_b)})["id"]
        access = service.companion
        access.config["enabled"] = True

        def save_profile(project: str, name: str):
            return access.handle(
                "remote.profiles.save",
                {
                    "project": project,
                    "name": name,
                    "harness": "core",
                    "provider": "openai",
                    "model": "gpt-4o-mini",
                    "local_only": False,
                },
            )

        prof_a = save_profile(proj_a, "Repo A")
        prof_b = save_profile(proj_b, "Repo B")

        def register_device(dev_id: str, profile_id: str, permissions: list[str]):
            service._write(
                "INSERT INTO companion_devices(id,name,token_hash,profiles,permissions,created,expires,revoked,principal) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    dev_id,
                    dev_id,
                    "hash_" + dev_id,
                    json.dumps([profile_id]),
                    json.dumps(permissions),
                    1.0,
                    9_999_999_999.0,
                    None,
                    "user@example.com",
                ),
            )
            return service._all("SELECT * FROM companion_devices WHERE id=?", (dev_id,))[0]

        phone_a = register_device(
            "phone_a", prof_a["id"], ["read", "tasks", "approve", "superagents"]
        )
        phone_b = register_device(
            "phone_b", prof_b["id"], ["read", "tasks", "approve", "superagents"]
        )
        phone_ro = register_device("phone_ro", prof_a["id"], ["read", "tasks", "approve"])
        admin = register_device("admin", prof_a["id"], ["read", "superagents"])
        assert not remote_rpc.dispatch(access, phone_ro, "companion.catalog", {}, None)["features"][
            "superagents_manage"
        ]
        with pytest.raises(PermissionError):
            remote_rpc.dispatch(
                access, phone_ro, "superagents.create", {"project": proj_a}, "no-create"
            )
        with pytest.raises(PermissionError):
            remote_rpc.dispatch(
                access, phone_ro, "superagents.memory.forget", {"agent_id": "any"}, "no-forget"
            )

        # Create on a shared Git project; companion serialization hides desktop paths.
        created = remote_rpc.dispatch(
            access,
            phone_a,
            "superagents.create",
            {"project": proj_a, "name": "Atlas", "role": "Checkout specialist"},
            "idem-create-1",
        )
        assert created["project_id"] == proj_a and created["name"] == "Atlas"
        assert created["memory_enabled"] is True
        assert "repo_path" not in created and "sessions" not in created
        # Idempotent replay returns the cached receipt.
        assert (
            remote_rpc.dispatch(
                access,
                phone_a,
                "superagents.create",
                {"project": proj_a, "name": "Atlas", "role": "Checkout specialist"},
                "idem-create-1",
            )
            == created
        )

        service.dispatch(
            "superagents.memory.remember",
            {"agent_id": created["id"], "content": "retry_after rule for checkout."},
        )

        # Unshared projects and foreign devices are denied before any row is written.
        with pytest.raises(PermissionError):
            remote_rpc.dispatch(
                access, phone_a, "superagents.create", {"project": proj_b}, "idem-create-2"
            )
        with pytest.raises(PermissionError):
            remote_rpc.dispatch(
                access, phone_b, "superagents.create", {"project": proj_a}, "idem-create-3"
            )
        assert len(service.dispatch("superagents.list", {})) == 1

        # Create from a shared session inherits its project; foreign sessions are denied.
        service._write(
            "INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?)",
            (
                "sess_remote_1",
                proj_a,
                "task",
                "Fix checkout timeout",
                "completed",
                json.dumps({"harness": "connection:codex", "provider": "agent", "model": ""}),
                json.dumps({"ok": True}),
                1.0,
                2.0,
            ),
        )
        from_session = remote_rpc.dispatch(
            access,
            phone_a,
            "superagents.create",
            {"session_id": "sess_remote_1", "name": "Retry Bot"},
            "idem-create-4",
        )
        assert from_session["project_id"] == proj_a
        assert from_session["preferred_harness"] == "connection:codex"
        with pytest.raises(PermissionError):
            remote_rpc.dispatch(
                access,
                phone_b,
                "superagents.create",
                {"session_id": "sess_remote_1"},
                "idem-create-5",
            )

        # Update rename + memory toggle + pause; provider switching stays off the companion API.
        updated = remote_rpc.dispatch(
            access,
            phone_a,
            "superagents.update",
            {"agent_id": created["id"], "name": "Atlas Prime", "memory_enabled": False},
            "idem-update-1",
        )
        assert updated["name"] == "Atlas Prime" and updated["memory_enabled"] is False
        assert "repo_path" not in updated and "sessions" not in updated
        with pytest.raises(ValueError):
            remote_rpc.dispatch(
                access,
                phone_a,
                "superagents.update",
                {"agent_id": created["id"], "memory_provider": "off"},
                "idem-update-2",
            )
        with pytest.raises(PermissionError):
            remote_rpc.dispatch(
                access,
                phone_b,
                "superagents.update",
                {"agent_id": created["id"], "name": "Hijacked"},
                "idem-update-3",
            )
        paused = remote_rpc.dispatch(
            access,
            phone_a,
            "superagents.update",
            {"agent_id": created["id"], "status": "paused"},
            "idem-update-4",
        )
        assert paused["status"] == "paused"

        # Neither task approvals nor administration alone grant deletion.
        with pytest.raises(PermissionError):
            remote_rpc.dispatch(
                access, admin, "superagents.delete", {"agent_id": created["id"]}, "no-delete"
            )
        with pytest.raises(PermissionError):
            remote_rpc.dispatch(
                access,
                phone_ro,
                "superagents.delete",
                {"agent_id": created["id"]},
                "idem-delete-ro",
            )
        deleted = remote_rpc.dispatch(
            access,
            phone_a,
            "superagents.delete",
            {"agent_id": created["id"], "clear_memory": True},
            "idem-delete-1",
        )
        assert deleted["deleted"] is True and deleted["cleared_memories"] >= 1
        # The Git repository itself is never touched.
        assert (repo_a / ".git").exists()
        remaining = remote_rpc.dispatch(access, phone_a, "superagents.list", {}, None)
        assert [a["id"] for a in remaining] == [from_session["id"]]

        # Catalog advertises the management capability for versioned clients.
        catalog = remote_rpc.dispatch(access, phone_a, "companion.catalog", {}, None)
        assert catalog["features"]["superagents_manage"] is True
    finally:
        service.close()


@pytest.mark.parametrize("switch_off", [True, False])
def test_delete_previews_and_clears_only_private_owner_even_if_provider_changes(
    tmp_path, switch_off
):
    repo = _init_git_repo(tmp_path / "store")
    service = DesktopService(tmp_path / "state")
    call = service.dispatch
    try:
        pid = call("projects.open", {"path": str(repo)})["id"]
        a, b = [
            call("superagents.create", {"project": pid, "name": name}) for name in ("Atlas", "Rook")
        ]
        store = service.superagents.store_for_repo(a["repo_id"])
        owners = [("agent", a["id"]), ("agent", b["id"]), ("repo", a["repo_id"])]
        for i, (scope, owner) in enumerate(owners):
            store.remember(
                f"Keep decision number {i} in this store",
                scope=scope,
                owner_id=owner,
                kind="decision",
            )
        if switch_off:
            call("superagents.update", {"id": a["id"], "memory_provider": "off"})
        assert call("superagents.delete.preview", {"id": a["id"]})["private_records"] == 1
        assert (
            call("superagents.delete", {"id": a["id"], "clear_memory": True})["cleared_memories"]
            == 1
        )
        assert [store.count_records(allowed_scopes=(owner,)) for owner in owners] == [0, 1, 1]
    finally:
        service.close()


def test_historical_private_memory_cleanup_requires_deleted_owner_and_current_count(tmp_path):
    repo = _init_git_repo(tmp_path / "old")
    service = DesktopService(tmp_path / "state")
    call = service.dispatch
    try:
        pid = call("projects.open", {"path": str(repo)})["id"]
        first, other = [
            call("superagents.create", {"project": pid, "name": name}) for name in ("Atlas", "Rook")
        ]
        store = service.superagents.store_for_repo(first["repo_id"])
        for agent in (first, other):
            store.remember(
                "Remember this example.", scope="agent", owner_id=agent["id"], kind="decision"
            )
        call("superagents.delete", {"id": first["id"], "clear_memory": False})
        items = call("superagents.retained", {"project": pid})["items"]
        assert items == [{"name": "Atlas", "id": first["id"], "private_records": 1}]
        params = dict(project=pid, **items[0])
        with pytest.raises(ValueError, match="deleted agent"):
            call("superagents.retained.clear", dict(params, id=other["id"]))
        with pytest.raises(ValueError, match="changed"):
            call("superagents.retained.clear", dict(params, private_records=3))
        assert call("superagents.retained.clear", params)["cleared_memories"] == 1
        assert call("superagents.retained", {"project": pid})["items"] == []
        assert store.count_records(allowed_scopes=(("agent", other["id"]),)) == 1
    finally:
        service.close()
