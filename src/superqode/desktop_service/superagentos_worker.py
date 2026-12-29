"""Execute a normal desktop coding thread inside an isolated SuperagentOS VM over VSOCK.

- Pushes a filtered snapshot of the project (excluding .git, .env, keys, and secrets)
  into a thread-scoped Agent Space over the private 0700 control socket.
- Streams guest CLI output back into the thread transcript in real time.
- Never mutates the host checkout automatically: pulls the unified guest diff into
  the job directory so the user can inspect and explicitly apply it.
"""

from __future__ import annotations

import asyncio
import codecs
import io
import tarfile
import tempfile
from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import subprocess
import threading
from typing import Any
from uuid import UUID
from .thread_spaces import open_space, cleanup_fingerprint
from .thread_space_sync import manifest, pull, stage_delta, sync_mac

from superqode.quorum.adapters import WRITABLE_CLI_COMMANDS
from superqode.quorum.superagentos import CLIENTS, GUEST_LOGIN_COMMANDS
from superqode.sandbox.superagentos import (
    SuperagentOSBackend,
    SuperagentOSError,
    identifier,
    project_bundle,
)


def resolve_guest_member(request: dict[str, Any]) -> str:
    """Guest subscriptions are independent of the host's harness and credentials."""
    harness = str(request.get("harness") or "")
    if not harness.startswith("superagentos:"):
        raise ValueError("Choose a guest CLI for the selected machine.")
    member = harness.removeprefix("superagentos:")
    if member not in CLIENTS or member == "superqode" or request.get("provider") != "agent":
        raise ValueError(
            "Choose Codex, Claude Code, Antigravity, or Grok inside the VM. Mac models stay on This Mac."
        )
    if request.get("interaction_mode", "code") != "code" or request.get("image_ids"):
        raise ValueError(
            "SuperagentOS supports coding turns with text context. Switch to This Mac for images, Plan, or Chat."
        )
    return member


def _guest_argv(member: str, prompt: str, session: str = "") -> list[str]:
    if member == "codex":
        args = [
            "saos",
            "agent",
            "run",
            "codex",
            "--",
            "exec",
            "--json",
            "--skip-git-repo-check",
            "--sandbox",
            "workspace-write",
        ]
        if session:
            args.extend(["resume", session])
        return [*args, "--", prompt]
    args = [prompt if arg == "{prompt}" else arg for arg in WRITABLE_CLI_COMMANDS[member][1:]]
    command = ["saos", "agent", "run", CLIENTS[member], "--", *args]
    return ["env", "SSH_TTY=vsock", *command] if member == "antigravity" else command


def _build_guest_prompt(request: dict[str, Any]) -> str:
    from .conversations import with_handoff

    enriched = with_handoff(dict(request))
    prompt = str(enriched.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("Enter a message before sending to SuperagentOS.")
    return prompt


async def run_superagentos_thread(request: dict[str, Any], directory: Path, emit, secrets) -> None:
    """Execute one normal thread turn inside a SuperagentOS VM over private VSOCK."""
    del secrets  # redaction is handled by worker.emit
    member = resolve_guest_member(request)
    client = CLIENTS[member]

    saos_cfg = request.get("superagentos")
    if not isinstance(saos_cfg, dict):
        raise ValueError("Select a SuperagentOS machine before running in SuperagentOS.")
    machine = identifier(str(saos_cfg.get("machine") or ""))
    network_mode = str(saos_cfg.get("network_mode") or "offline").strip().lower()
    if network_mode not in {"offline", "nat"}:
        raise ValueError("Choose offline or nat network mode for SuperagentOS.")
    auto_start = saos_cfg.get("auto_start") is True
    prompt = _build_guest_prompt(request)
    cwd = Path(request["cwd"]).resolve()

    cancel_ev = threading.Event()

    def _run_sync() -> dict[str, Any]:
        backend = SuperagentOSBackend(timeout=30, cancel_event=cancel_ev)
        info = backend.status(machine)
        actual_network = str(info.get("network") or "unknown")
        if actual_network != network_mode:
            raise ValueError(
                f"SuperagentOS machine {machine} is in {actual_network} mode, expected {network_mode}. "
                "Update the target selection before running."
            )
        if info.get("power") == "stopped":
            if not auto_start:
                raise ValueError(f"Start SuperagentOS machine {machine} or enable Auto-start.")
            emit(
                "harness_event",
                {
                    "event": "superagentos.status",
                    "payload": {
                        "machine": machine,
                        "name": str(info.get("name") or machine),
                        "network": actual_network,
                        "agent": member,
                        "phase": "starting",
                        "detail": f"Starting SuperagentOS VM {info.get('name') or machine}...",
                    },
                },
            )
            backend.start(machine)
            info = backend.status(machine)
        if info.get("network") != network_mode:
            raise ValueError("The guest network changed. Select the machine again.")
        if info.get("power") != "running":
            raise ValueError(f"SuperagentOS machine {machine} is not running.")

        machine_name = str(info.get("name") or machine)
        emit(
            "harness_event",
            {
                "event": "superagentos.status",
                "payload": {
                    "machine": machine,
                    "name": machine_name,
                    "network": actual_network,
                    "agent": member,
                    "phase": "checking",
                    "detail": f"Checking {client} inside {machine_name}...",
                },
            },
        )
        ready_reply = backend.exec(
            machine,
            ["saos", "ready", "--agent", client, "--json"],
            timeout_sec=15,
        )
        try:
            ready_json = json.loads(ready_reply.get("stdout") or "{}")
        except ValueError:
            ready_json = {}
        if (
            ready_reply.get("exit_code") != 0
            or ready_reply.get("timed_out")
            or not isinstance(ready_json, dict)
            or ready_json.get("ready") is not True
        ):
            login_cmd = GUEST_LOGIN_COMMANDS.get(member, f"saos agent run {client} -- login")
            raise SuperagentOSError(
                f"{member.capitalize()} is not ready inside {machine_name}. "
                f"Open Setup Guide or run `saos setup` and `{login_cmd}` inside the VM."
            )

        def status(phase, detail, space=""):
            emit(
                "harness_event",
                {
                    "event": "superagentos.status",
                    "payload": {
                        "machine": machine,
                        "name": machine_name,
                        "space": space,
                        "network": actual_network,
                        "agent": member,
                        "phase": phase,
                        "detail": detail,
                    },
                },
            )

        status("syncing", "Checking the project and thread workspace…")
        bundle = project_bundle(cwd)
        current = manifest(bundle)
        with open_space(request, machine_name, bundle, current, backend) as link:
            path = "/work/" + link.space
            if not link.fresh:
                status("syncing", f"Checking Mac changes against {path}…", link.space)
                sync_mac(backend, link, directory, bundle, current)
            link.verify(backend)
            session = link.session if member == "codex" else ""
            if request.get("session_id") and session != request["session_id"]:
                raise ValueError(
                    "Saved session does not match this Agent Space. Start a new thread."
                )
            verb = "Resuming" if session else "Running"
            status(
                "running", f"{verb} {member.capitalize()} in {machine_name} ({path})…", link.space
            )
            _execute(backend, link, member, prompt, emit)
            patch = pull(backend, link)
            changes = stage_delta(directory, link, bundle, patch)
            try:
                fingerprint = cleanup_fingerprint(backend, machine, link.space, patch)
            except (OSError, SuperagentOSError, ValueError):
                # The coding result is usable, but automated deletion must stay disabled.
                fingerprint = ""
            link.update(dirty=int(bool(changes)), fingerprint=fingerprint)
            return {
                "machine": machine,
                "machine_name": machine_name,
                "space": link.space,
                "network": actual_network,
                "agent": member,
                "has_changes": bool(changes),
                "resumed": bool(session),
                "persistent": True,
                **changes,
            }, link.session if member == "codex" else ""

    try:
        outcome, session_id = await asyncio.to_thread(_run_sync)
    finally:
        cancel_ev.set()
    emit("harness_event", {"event": "superagentos.diff", "payload": outcome})
    emit(
        "result",
        {
            "status": "completed",
            "execution_target": "superagentos",
            "superagentos": outcome,
            "native_continuity": False,
            "vendor_continuity": bool(session_id),
            "session_id": session_id,
            "harness_digest": request["_desktop_connection"]["digest"],
        },
    )


def _execute(backend, link, member, prompt, emit):
    """Decode incrementally. Only assistant text belongs in the conversation."""
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    buffer = ""
    started = False
    completed = False
    streamed = False
    failure = ""
    invalid_session = False

    def delta(text):
        if text:
            emit("harness_event", {"event": "delta", "payload": {"text": text}})

    def consume(text, final=False):
        nonlocal buffer, started, completed, failure, invalid_session
        if member != "codex":
            delta(text)
            return
        buffer += text
        lines = buffer.split("\n")
        buffer = "" if final else lines.pop()
        for line in lines:
            if not line.strip():
                continue
            # CLI banners and diagnostics may share stdout with JSONL. Only
            # forward known assistant events, and let stderr explain failures.
            try:
                event = json.loads(line)
            except (ValueError, RecursionError):
                continue
            if not isinstance(event, dict):
                continue
            kind = event.get("type")
            if kind == "thread.started":
                session = event.get("thread_id")
                try:
                    if not isinstance(session, str):
                        raise ValueError
                    value = UUID(session)
                except ValueError:
                    invalid_session = True
                    continue
                link.bind_codex(value)
                started = True
            elif kind == "item.completed":
                item = event.get("item")
                if (
                    isinstance(item, dict)
                    and item.get("type") == "agent_message"
                    and isinstance(item.get("text"), str)
                ):
                    delta(item["text"])
            elif kind == "turn.completed":
                completed = True
            elif kind == "turn.failed":
                error = event.get("error")
                if isinstance(error, dict):
                    error = error.get("message")
                failure = str(error or "Codex turn failed.")[:500]

    def stream(kind, data):
        nonlocal streamed
        if kind == "stdout" and isinstance(data, (bytes, bytearray)):
            streamed = True
            consume(decoder.decode(data))

    result = backend.exec(
        link.machine,
        _guest_argv(member, prompt, link.session),
        space=link.space,
        timeout_sec=600,
        on_event=stream,
    )
    if result.get("timed_out"):
        raise SuperagentOSError(f"{member.capitalize()} timed out inside SuperagentOS.")
    consume(decoder.decode(b"", final=True) if streamed else result.get("stdout", ""), final=True)
    if result["exit_code"] or failure:
        detail = (str(result.get("stderr") or "").strip() or failure or "No diagnostic received.")[
            :500
        ]
        raise SuperagentOSError(
            f"{member.capitalize()} exited with code {result['exit_code']}: {detail}"
        )
    if member == "codex" and (invalid_session or not (started and completed)):
        raise ValueError("Codex did not confirm the thread and turn. Check the VM before retrying.")


@contextmanager
def _candidate(directory: Path, bundle: bytes, patch: str):
    """Build a private Git tree for validation. Remove the project copy after each use."""
    from superqode.quorum.superagentos import _install_patch

    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        tree = Path(tmp)

        def git(*args: str) -> bytes:
            return subprocess.run(
                ["git", *args], cwd=tree, check=True, capture_output=True, timeout=60
            ).stdout

        # Only unpack a snapshot from this Mac, never an archive from a guest.
        with tarfile.open(fileobj=io.BytesIO(bundle), mode="r:gz") as archive:
            executable = {entry.name for entry in archive.getmembers() if entry.mode & 0o111}
            archive.extractall(tree, filter="data")
        git("init", "-q")
        git("add", "-f", "--", ".")
        base = git("write-tree").decode().strip()
        _install_patch(tree, patch, base)
        yield tree, base, git, executable


def stage_guest_patch(directory: Path, bundle: bytes, patch: str) -> dict[str, Any]:
    if len(patch.encode()) > 512 * 1024:
        raise ValueError("Guest diff exceeds the review limit. Inspect it inside the VM.")
    with _candidate(directory, bundle, patch) as candidate:
        return _record_patch(directory, *candidate)


def _record_patch(directory, tree, base, git, executable):
    from superqode.quorum.workflow import _worktree_change_operations

    paths = sorted(name for _, name in _worktree_change_operations(tree, base))
    if not paths:
        raise ValueError("The guest patch contains no reviewable changes.")
    originals = {}
    targets = {}
    for name in paths:
        old = subprocess.run(
            ["git", "cat-file", "blob", f"{base}:{name}"], cwd=tree, capture_output=True, timeout=60
        )
        if b"\0" in old.stdout:
            raise ValueError("Binary files require manual review.")
        originals[name] = (
            {"sha256": hashlib.sha256(old.stdout).hexdigest(), "executable": name in executable}
            if old.returncode == 0
            else None
        )
        dest = tree / name
        targets[name] = (
            {
                "sha256": hashlib.sha256(dest.read_bytes()).hexdigest(),
                "exec": dest.stat().st_mode & 0o111,
            }
            if dest.exists()
            else None
        )
    git("add", "-A", "--", ".")
    rendered = git("diff", "--cached", "--no-ext-diff", "--no-textconv", "--no-renames", base, "--")
    if not rendered or len(rendered) > 512 * 1024 or b"Binary files " in rendered:
        raise ValueError("This diff requires manual review in the VM.")
    rendered.decode("utf-8")
    digest = hashlib.sha256(rendered).hexdigest()
    (directory / "superagentos-guest.patch").write_bytes(rendered)
    manifest = json.dumps(
        {"originals": originals, "targets": targets, "patch_sha256": digest}, sort_keys=True
    )
    (directory / "guest-manifest.json").write_text(manifest, encoding="utf-8")
    return {
        "patch_sha256": digest,
        "manifest_sha256": hashlib.sha256(manifest.encode()).hexdigest(),
        "files_changed": paths,
    }


def review_guest_patch(directory: Path, receipt: dict[str, Any]) -> dict[str, Any]:
    source = directory / "superagentos-guest.patch"
    if source.is_symlink() or not source.is_file():
        raise ValueError("No guest patch available.")
    raw = source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if receipt.get("patch_sha256") != digest:
        raise ValueError("Guest patch changed. Run a fresh turn.")
    from superqode.quorum.workflow import _surface_concurrent_archived_edits

    marker = directory / "superagentos-applied.json"
    record = json.loads(marker.read_bytes()) if marker.is_file() and not marker.is_symlink() else {}
    _surface_concurrent_archived_edits(record)
    return {
        "diff": raw.decode("utf-8"),
        "patch_sha256": digest,
        "applied": marker.exists(),
        "apply_warning": record.get("apply_warning", ""),
    }


def apply_superagentos_thread_patch(
    root: Path, job_dir: Path, *, expected_sha256: str, receipt: dict[str, Any]
) -> dict[str, Any]:
    from superqode.quorum.workflow import (
        _sync_worktree_changes,
        _surface_concurrent_archived_edits,
        _VnodeMutationWatcher,
    )

    review = review_guest_patch(job_dir, receipt)
    if review["applied"]:
        raise ValueError("This patch was already applied.")
    raw = (job_dir / "guest-manifest.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt.get("manifest_sha256"):
        raise ValueError("Guest candidate changed. Run a fresh turn.")
    manifest = json.loads(raw)
    if (
        not expected_sha256
        or expected_sha256 != review["patch_sha256"]
        or expected_sha256 != manifest["patch_sha256"]
    ):
        raise ValueError("Review this patch before applying it.")
    root = root.resolve()
    for name, original in manifest["originals"].items():
        if original is None:
            continue
        path = root / name
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"File changed before Apply. Review {name} again.")
        mode = path.stat().st_mode & 0o777
        if bool(mode & 0o111) != original["executable"]:
            raise ValueError(f"File permissions changed before Apply. Review {name} again.")
        original["mode"] = mode

    with (
        _candidate(job_dir, project_bundle(root), review["diff"]) as (tree, base, _, _),
        closing(_VnodeMutationWatcher()) as watcher,
    ):
        changed, backups, records = _sync_worktree_changes(
            root,
            tree,
            base,
            expected_originals=manifest["originals"],
            expected_targets=manifest["targets"],
            backup_archive_dir=job_dir.parent.parent / "thread-originals" / job_dir.name,
            watcher=watcher,
        )
        record = {
            "applied": True,
            "patch_sha256": expected_sha256,
            "files_changed": changed,
            "pre_apply_backups": backups,
            "pre_apply_archive_records": records,
        }
        _surface_concurrent_archived_edits(record, watcher=watcher)
        try:
            (job_dir / "superagentos-applied.json").write_text(json.dumps(record), encoding="utf-8")
        except OSError as exc:
            record["apply_warning"] = (
                f"Changes applied. Could not save the receipt ({exc}). Check the checkout before retrying. "
                + record.get("apply_warning", "")
            )
        return record
