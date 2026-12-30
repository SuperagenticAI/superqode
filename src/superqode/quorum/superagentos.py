"""Quorum's subscription-only guest routes and checkpoint lifecycle."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from typing import Any, Iterator, TYPE_CHECKING
from uuid import uuid4

from superqode.sandbox.superagentos import (
    SuperagentOSBackend,
    SuperagentOSError,
    excluded,
    identifier,
    project_bundle,
)
from .adapters import NATIVE_CLI_COMMANDS, WRITABLE_CLI_COMMANDS, MODEL_FAMILY, cli_argv

if TYPE_CHECKING:
    from .workflow import _WorkflowContext

CLIENTS = {
    "codex": "codex",
    "grok": "grok",
    "antigravity": "agy",
    "claude": "claude",
    "superqode": "superqode",
}

GUEST_LOGIN_COMMANDS = {
    "codex": "saos agent run codex -- login --device-auth",
    "claude": "saos agent run claude -- auth login",
    "antigravity": "saos agent run agy -- login --no-browser",
    "grok": "saos agent run grok -- login --device-auth",
    "superqode": "saos agent run superqode -- auth --help",
}


def probe_guest_agents(
    machine: str,
    members: list[str] | None = None,
    *,
    timeout: float = 12,
) -> dict[str, Any]:
    """Check guest installations locally. Vendor sign-in is deliberately not probed."""
    machine_id = identifier(machine)
    requested = list(members or ("codex", "claude", "antigravity", "grok"))
    backend = SuperagentOSBackend(timeout=timeout)
    row = backend.status(machine_id)
    power = str(row.get("power") or "unknown")
    network = str(row.get("network") or "unknown")
    agents: list[dict[str, Any]] = []
    for member in requested:
        client = CLIENTS.get(member)
        if not client:
            continue
        login_cmd = GUEST_LOGIN_COMMANDS.get(member, f"saos agent run {client} -- login")
        entry: dict[str, Any] = {
            "id": member,
            "client": client,
            "family": MODEL_FAMILY.get(member, member),
            "ready": False,
            "status": "stopped" if power != "running" else "setup_needed",
            "reason": "",
            "install_cmd": "saos setup",
            "login_cmd": login_cmd,
        }
        if power != "running":
            entry["reason"] = "Start the machine first to check agent readiness."
            agents.append(entry)
            continue
        try:
            reply = backend.exec(
                machine_id,
                ["saos", "ready", "--agent", client, "--json"],
                timeout_sec=timeout,
            )
            payload = json.loads(reply.get("stdout") or "{}") if reply.get("stdout") else {}
            checks = payload.get("checks") if isinstance(payload, dict) else None
            if isinstance(checks, list):
                # saos reports host prerequisites first. Inspect the requested
                # executable by name, never an optional tool or another client.
                statuses = {
                    item["name"]: item.get("status")
                    for item in checks
                    if isinstance(item, dict) and isinstance(item.get("name"), str)
                }
                if statuses.get(client) == "ok":
                    entry["installed"] = True
                if statuses.get(client) == "invalid-install":
                    entry.update(
                        status="invalid_install",
                        reason=(
                            f"The VM package check failed for {client}. Open Quorum to check recovery."
                            if client == "agy"
                            else f"Review the {client} installation in SuperagentOS."
                        ),
                    )
                    agents.append(entry)
                    continue
                if not reply.get("timed_out") and statuses.get(client) == "missing":
                    entry.update(
                        installed=False,
                        status="not_installed",
                        reason=f"Install {client} in the VM with saos setup.",
                    )
                    agents.append(entry)
                    continue
                if statuses.get(client + ".credentials") == "unavailable":
                    entry.update(
                        status="needs_login",
                        reason=f"Check the credentials for {client} in the VM.",
                    )
                    agents.append(entry)
                    continue
            if (
                reply.get("exit_code") == 0
                and not reply.get("timed_out")
                and isinstance(payload, dict)
                and payload.get("ready") is True
            ):
                entry["ready"] = True
                entry["installed"] = True
                entry["status"] = "ready"
            else:
                detail = ""
                if isinstance(payload, dict):
                    checks = (
                        payload.get("checks") or payload.get("issues") or payload.get("missing")
                    )
                    if isinstance(payload.get("reason"), str) and payload["reason"].strip():
                        detail = payload["reason"].strip()
                    elif isinstance(checks, list) and checks:
                        detail = "; ".join(
                            str(
                                item.get("message")
                                or item.get("detail")
                                or item.get("name")
                                or item
                            )
                            if isinstance(item, dict)
                            else str(item)
                            for item in checks[:3]
                        )
                if not detail:
                    detail = (reply.get("stderr") or "").strip()[:240]
                lower = detail.lower()
                if any(
                    tok in lower
                    for tok in ("not installed", "not found", "missing binary", "command not found")
                ):
                    entry["status"] = "not_installed"
                    entry["reason"] = detail or f"Install {client} with saos setup, then sign in."
                elif any(
                    tok in lower for tok in ("login", "auth", "credential", "token", "sign in")
                ):
                    entry["status"] = "needs_login"
                    entry["reason"] = detail or f"Sign in inside the guest using: {login_cmd}"
                else:
                    entry["status"] = "setup_needed"
                    entry["reason"] = (
                        detail
                        or f"Install with saos setup if missing, then sign in with: {login_cmd}"
                    )
        except (ValueError, OSError, SuperagentOSError) as exc:
            entry["status"] = "error"
            entry["reason"] = str(exc)
        agents.append(entry)
    return {
        "machine": machine_id,
        "name": str(row.get("name") or machine_id),
        "power": power,
        "network": network,
        "os_version": str(row.get("os_version") or ""),
        "agents": agents,
    }


@dataclass(frozen=True)
class SuperagentOSConfig:
    machine: str = ""
    space: str = "quorum"
    network_mode: str = "offline"
    verifier_isolation: str = "overlay_fork"
    auto_start: bool = False

    def __post_init__(self) -> None:
        if self.machine != "":
            identifier(self.machine)
        identifier(self.space)
        if self.network_mode not in ("offline", "nat"):
            raise ValueError("Choose offline or nat for SuperagentOS.")
        if self.verifier_isolation not in ("overlay_fork", "ephemeral_vm"):
            raise ValueError("Choose overlay_fork or ephemeral_vm for verification.")
        if type(self.auto_start) is not bool:
            raise ValueError("auto_start must be a boolean.")

    @classmethod
    def parse(cls, value: Any) -> SuperagentOSConfig:
        if isinstance(value, cls):
            return value
        if not isinstance(value, dict):
            raise ValueError("superagentos must be a mapping.")
        try:
            return cls(**value)
        except TypeError as exc:
            raise ValueError("Unknown SuperagentOS option.") from exc

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def check_machine(
    backend: SuperagentOSBackend, machine: str, config: SuperagentOSConfig, *, start: bool = False
) -> dict:
    if not machine:
        raise ValueError("Select a SuperagentOS machine with --saos-machine.")
    row = backend.status(machine)
    if row.get("network") != config.network_mode:
        raise ValueError(
            f"Choose a machine in {config.network_mode} mode. Network changes require explicit consent."
        )
    if start and row.get("power") == "stopped":
        backend.start(machine)
        return check_machine(backend, machine, config)
    if row.get("power") != "running":
        raise ValueError(f"Start SuperagentOS machine {machine} or enable auto_start.")
    return row


# Older SuperagentOS images rebuild the entire environment inside access.run,
# dropping AGY_CLI_DISABLE_AUTO_UPDATE from the parent. Extend just that
# process's environment builder, then run the normal saos CLI including its
# package validation, credential policy, umask and error handling.
_MANAGED_AGY = """\
import runpy, sys
sys.path.insert(0, "/usr/local/lib/superagentos")
import access
environment = access.environment
def managed_environment(tool, refs):
    env = environment(tool, refs)
    if tool == "agy":
        env["AGY_CLI_DISABLE_AUTO_UPDATE"] = "true"
    return env
access.environment = managed_environment
sys.argv = sys.argv[1:]
runpy.run_path("/usr/local/bin/saos", run_name="__main__")
"""


def _agy_command(command: list[str], managed: bool) -> list[str]:
    if managed:
        command = ["/usr/bin/python3", "-I", "-B", "-c", _MANAGED_AGY, *command]
    return ["env", "SSH_TTY=vsock", *command]


def _check_cli_options(backend, machine, member, options):
    """Check the selected VM CLI's flags before uploading a project or spending a turn."""
    client = CLIENTS[member]
    command = ["saos", "agent", "run", client, "--"]
    if member == "codex":
        command.append("exec")
    command.append("--help")
    if member == "antigravity":
        command = _agy_command(command, True)
    reply = backend.exec(machine, command, timeout_sec=20)
    if reply["exit_code"] or reply.get("timed_out"):
        raise ValueError(
            f"Could not check the {client} CLI options inside the VM. Refresh the machine."
        )
    help_text = reply["stdout"] + "\n" + reply["stderr"]
    flags = []
    if options.get("model"):
        flags.append("--model")
    if options.get("reasoning_effort"):
        flags.append({"codex": "--config", "grok": "--reasoning-effort"}.get(member, "--effort"))
    for flag in flags:
        if flag not in help_text:
            raise ValueError(
                f"The VM's {client} CLI lacks {flag}. Choose CLI defaults under Models & reasoning "
                "or update the managed CLI in SuperagentOS."
            )


def _guest_failure(result, member):
    # saos reports installation failures as JSON on stdout. Never paste a
    # provider response or arbitrary guest JSON into a user-visible error.
    try:
        payload = json.loads(result.get("stdout") or "{}")
    except ValueError:
        payload = {}
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, str) and "installation differs from the lock" in error:
        return f"{member} changed inside the VM. Refresh Quorum to check the managed installation."
    if result.get("stderr", "").strip():
        return result["stderr"].strip()[:500]
    return f"{member or 'Guest command'} exited with code {result.get('exit_code', '?')}."


def _maintenance(backend, machine, action, clients):
    reply = backend.exec(
        machine,
        ["/usr/bin/python3", "-I", "-B", "-", action, *clients],
        stdin=Path(__file__).with_name("guest_maintenance.py").read_bytes(),
        timeout_sec=45,
    )
    if reply["exit_code"] or reply.get("timed_out"):
        raise ValueError("Could not verify the original managed package.")
    payload = json.loads(reply["stdout"])
    if not isinstance(payload, dict):
        raise ValueError("Invalid managed package response.")
    return payload


def _ready_check(backend, machine, client):
    reply = backend.exec(machine, ["saos", "ready", "--agent", client, "--json"])
    if reply.get("timed_out"):
        raise ValueError(f"Timed out checking {client} in the VM.")
    data = json.loads(reply["stdout"])
    if not isinstance(data, dict):
        raise ValueError("Unexpected guest readiness response.")
    checks = [c for c in data.get("checks", []) if isinstance(c, dict)]
    entry = next((c for c in checks if c.get("name") == client), {})
    other_failures = any(
        c.get("name") != client and c.get("required") is True and c.get("status") != "ok"
        for c in checks
    )
    ok = not reply["exit_code"] and data.get("ready") is True and not other_failures
    return ok and (not entry or entry.get("status") == "ok"), entry, other_failures


def install_missing_agent(machine: str, member: str) -> dict:
    """Explicit macOS action. The VM chooses and verifies its own pinned Linux build."""
    machine = identifier(machine)
    client = CLIENTS.get(member)
    if not client:
        raise ValueError("Choose a supported VM agent.")
    backend = SuperagentOSBackend(timeout=240)
    check_machine(backend, machine, SuperagentOSConfig(machine=machine, network_mode="nat"))
    ready, entry, other_failures = _ready_check(backend, machine, client)
    if ready or entry.get("status") != "missing" or other_failures:
        raise ValueError("The installation status changed. Refresh the VM agents first.")
    reply = backend.exec(machine, ["saos", "agent", "install", client, "--apply"], timeout_sec=225)
    if reply["exit_code"] or reply.get("timed_out"):
        raise ValueError(
            f"SuperagentOS could not install {client}. Check the VM network and available space."
        )
    ready, entry, _ = _ready_check(backend, machine, client)
    if not ready or entry.get("verified") is not True or entry.get("source") != "installed":
        raise ValueError(f"SuperagentOS could not verify the new {client} installation.")
    return {"installed": True, "member": member, "machine": machine}


def guest_routes(
    config: SuperagentOSConfig,
    members: list[str],
    writers: set[str],
    allowed: bool,
    *,
    allow_start: bool = True,
    repair: bool = False,
) -> tuple[dict, list[dict], list[str]]:
    blockers = []
    metadata = config.to_dict()
    stopped_pending_autostart = False
    try:
        if not allowed:
            raise ValueError("Quorum execution is disabled for this project.")
        backend = SuperagentOSBackend(timeout=8)
        metadata["transport"] = backend.transport
        if backend.transport != "saos-vm":
            version = backend.ping()
            metadata.update({k: version[k] for k in ("app_version", "os_version") if k in version})
        if allow_start:
            row = check_machine(backend, config.machine, config, start=config.auto_start)
        else:
            if not config.machine:
                raise ValueError("Select a SuperagentOS machine with --saos-machine.")
            row = backend.status(config.machine)
            if row.get("network") != config.network_mode:
                raise ValueError(
                    f"Choose a machine in {config.network_mode} mode. Network changes require explicit consent."
                )
            if row.get("power") == "stopped":
                if config.auto_start:
                    stopped_pending_autostart = True
                    metadata["will_auto_start"] = True
                else:
                    raise ValueError(
                        f"Start SuperagentOS machine {config.machine} or enable auto_start."
                    )
            elif row.get("power") != "running":
                raise ValueError(
                    f"Start SuperagentOS machine {config.machine} or enable auto_start."
                )
        metadata["name"] = row.get("name") or config.machine
        metadata["power"] = row["power"]
    except (ValueError, OSError, SuperagentOSError) as exc:
        blockers.append(str(exc))
    routes = []
    for member in members:
        client = CLIENTS.get(member)
        managed = pending = missing = False
        problem = blockers[0] if blockers else ""
        if not client:
            problem = f"{member} is unavailable in SuperagentOS. Choose {', '.join(CLIENTS)}."
        elif not problem and not stopped_pending_autostart:
            setup = f"Inside the guest run saos setup and saos agent run {client} -- login, then check saos ready --agent {client} --json."
            try:
                ready, entry, other_failures = _ready_check(backend, config.machine, client)
                missing = not ready and entry.get("status") == "missing" and not other_failures
                if entry.get("status") == "invalid-install":
                    setup = f"The {client} installation failed the VM package check. Review it in SuperagentOS before restarting."
                    if client == "agy" and not other_failures:
                        if repair:
                            restored = _maintenance(backend, config.machine, "restore", [client])
                            if not restored.get("retained"):
                                raise ValueError("Missing Antigravity recovery receipt.")
                            metadata["retained_agy_package"] = restored["retained"]
                            ready, entry, _ = _ready_check(backend, config.machine, client)
                            if not ready or entry.get("verified") is not True:
                                raise ValueError(
                                    "Antigravity did not pass verification after recovery."
                                )
                        else:
                            check = _maintenance(backend, config.machine, "inspect", [client])
                            pending = check.get("recoverable") is True
                managed = (
                    ready and entry.get("verified") is True and entry.get("source") == "installed"
                )
                if not ready and not pending:
                    problem = setup
            except (ValueError, OSError, SuperagentOSError) as exc:
                problem = f"{exc}. {setup}"
        reason = (
            "Machine is stopped and will start automatically when Quorum launches."
            if (stopped_pending_autostart and not problem)
            else problem
        )
        routes.append(
            dict(
                id=member,
                client=client,
                available=not problem,
                managed=managed,
                missing=missing,
                restore_on_start=pending,
                reason=reason,
                host=config.machine,
                family=MODEL_FAMILY.get(member, member),
                permission="isolated writer" if member in writers else "read-only",
                destination="SuperagentOS · " + config.machine,
                billing="Guest subscription CLI",
                read_only_enforced=True,
            )
        )
    clients = [r["client"] for r in routes if r["managed"] or r["restore_on_start"]]
    if clients:
        try:
            versions = _maintenance(backend, config.machine, "versions", clients).get("versions")
            if isinstance(versions, dict):
                for route in routes:
                    if route["client"] in clients:
                        route["pinned_version"] = str(versions.get(route["client"], ""))[:48]
        except (ValueError, OSError, SuperagentOSError):
            pass  # The optional label cannot override saos ready.
    metadata["managed_clients"] = [r["client"] for r in routes if r["managed"]]
    return metadata, routes, blockers


def _install_patch(tree: Path, patch: str, base: str) -> None:
    """Validate a cumulative, untrusted patch in a disposable index before any writes."""
    from .workflow import _worktree_change_operations

    tree = tree.resolve(strict=True)
    with tempfile.TemporaryDirectory(dir=tree.parent) as folder:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(folder) / "index"))

        def git(*args: str, data: bytes | None = None) -> bytes:
            result = subprocess.run(
                ["git", *args], cwd=tree, env=env, input=data, capture_output=True, timeout=60
            )
            if result.returncode:
                raise ValueError("Guest diff does not apply cleanly to the selected base.")
            return result.stdout

        git("read-tree", base)
        if patch:
            git("apply", "--cached", "--whitespace=nowarn", "-", data=patch.encode())
        changed = git("diff", "--cached", "--no-renames", "--name-only", "-z", base, "--")
        paths = {name.decode() for name in changed.split(b"\0") if name}
        # A later repair can remove changes from an earlier round.
        paths.update(name for _, name in _worktree_change_operations(tree, base))
        replacements = {}
        for name in paths:
            path = tree / name
            if (
                excluded(name)
                or path.resolve() != path
                or not path.is_relative_to(tree)
                or path.is_symlink()
                or (path.exists() and not path.is_file())
            ):
                raise ValueError("Guest changed a linked, sensitive or unsupported file.")
            entry = git("--literal-pathspecs", "ls-files", "-s", "-z", "--", name)
            if not entry:
                replacements[path] = None
                continue
            mode, blob, _ = entry.split(b" ", 2)
            if mode not in (b"100644", b"100755") or entry.count(b"\0") != 1:
                raise ValueError("Guest patch must contain ordinary files.")
            content = git("cat-file", "blob", blob.decode())
            if b"\0" in content:
                raise ValueError("Binary changes require manual review.")
            replacements[path] = (content, int(mode, 8) & 0o777)
        for path, replacement in replacements.items():
            if replacement is None:
                path.unlink(missing_ok=True)
            else:
                path.parent.mkdir(exist_ok=True, parents=True)
                with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
                    file.write(replacement[0])
                os.chmod(file.name, replacement[1])
                os.replace(file.name, path)
        actual = {name for _, name in _worktree_change_operations(tree, base)}
        if actual != {name.decode() for name in changed.split(b"\0") if name}:
            raise ValueError("Guest patch includes ignored or unreviewable changes.")


def _trace_rows(text: str) -> list[dict]:
    rows = []
    for line in text.splitlines():
        if line.strip():
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("Expected a JSON object in the SuperagentOS trace.")
            rows.append(row)
    return rows


def _receipt(result: dict) -> dict:
    # Real SuperagentOS v0.6.1 `saos exec --track` captures child output into
    # logs and prints one JSON receipt object on stdout containing inline
    # stdout/stderr excerpts, byte counts and file-change metadata.
    raw = result.get("stdout", "").strip()
    if raw:
        try:
            row = json.loads(raw)
        except ValueError:
            row = None
        if isinstance(row, dict):
            if isinstance(row.get("error"), str) and "run" not in row:
                raise SuperagentOSError(f"saos exec failed: {row['error']}")
            if (
                isinstance(row.get("run"), str)
                and type(row.get("exit_code")) is int
                and isinstance(row.get("stdout"), str)
                and isinstance(row.get("stderr"), str)
            ):
                result["stdout"] = row["stdout"]
                result["stderr"] = row["stderr"]
                return row
    raise ValueError("Missing saos exec --track receipt. Check the guest OS version.")


def _has_file_changes(receipt: dict) -> bool:
    if receipt.get("tracking_error"):
        raise SuperagentOSError(f"Guest file tracking failed: {receipt['tracking_error']}")
    change_count = receipt.get("change_count")
    if type(change_count) is int and change_count > 0:
        return True
    files_changed = receipt.get("files_changed")
    if isinstance(files_changed, dict):
        return any(bool(items) for items in files_changed.values())
    if isinstance(files_changed, list):
        return bool(files_changed)
    raise ValueError("Malformed files_changed in saos exec --track receipt.")


class GuestWorkflow:
    """One main writer space. Independent calls see only frozen checkpoint forks."""

    def __init__(self, ctx: _WorkflowContext, metadata: dict, base: str):
        self.ctx = ctx
        self.config = ctx.config.superagentos
        self.backend = SuperagentOSBackend(cancel_event=ctx.cancel_event)
        self.machine = self.config.machine
        self.space = self.config.space
        self.base = base
        self.meta = metadata
        for key in ("checkpoints", "saos_run_ids", "saos_traces"):
            metadata.setdefault(key, [])
        self.label = metadata.get("writer_checkpoint", "")
        self.prepared = False
        self._forks: dict[str, set[str]] = {}

    def _set_activity(
        self,
        detail: str,
        *,
        space: str = "",
        mode: str = "",
        member: str = "",
        action: str = "",
    ) -> None:
        with self.ctx.reservation_lock:
            self.meta["current_activity"] = {
                "detail": detail,
                "space": space or self.space,
                "mode": mode,
                "member": member,
                "updated_at": time.time(),
            }
            if action:
                self.ctx.record(
                    self.ctx.stage,
                    action,
                    member,
                    detail,
                    machine=self.machine,
                    space=space or self.space,
                )

    def prepare(self) -> None:
        from .workflow import _prepare_build_worktree

        if self.prepared:
            return
        check_machine(self.backend, self.machine, self.config)
        for member, options in self.ctx.config.agent_options.items():
            if CLIENTS.get(member) in self.meta.get("managed_clients", []):
                _check_cli_options(self.backend, self.machine, member, options)
        build = next((stage for stage in self.ctx.config.stages if stage.kind == "build"), None)
        tree = self.ctx.root
        if build:
            tree = _prepare_build_worktree(
                tree, self.ctx.run_dir / "worktrees" / build.id, self.base
            )
        if not self.label:
            self._set_activity(
                f"Pushing filtered repository snapshot to /work/{self.space} over VSOCK",
                mode="push",
                action="saos_push",
            )
            self.backend.push_bundle(self.machine, self.space, project_bundle(tree), self.base)
            self.save("base")
            self._set_activity(
                f"Base checkpoint {self.label} ready in /work/{self.space}",
                mode="checkpoint",
            )
        else:
            current = self.backend.pull_diff(self.machine, self.space, self.base)
            if current.get("diff") != self.meta.get("writer_diff", ""):
                raise ValueError("Guest candidate changed since pause. Choose a fresh space.")
        self.prepared = True

    def execute(
        self, argv: list[str], *, space: str = "", timeout: int = 60, stdin: bytes | None = None
    ) -> dict:
        result = self.backend.exec(
            self.machine,
            argv,
            space=space,
            stdin=stdin,
            timeout_sec=self.ctx.budget.remaining_timeout(timeout),
        )
        if result.get("timed_out") or result["exit_code"]:
            raise SuperagentOSError(
                f"{' '.join(argv[:3])} failed ({result['exit_code']}): {result['stderr'][:500]}"
            )
        return result

    def save(self, suffix: str) -> None:
        label = f"sq-{uuid4().hex[:10]}-{suffix}"
        self.execute(["saos", "checkpoint", "save", self.space, label])
        self.label = label
        self.meta["checkpoints"].append(label)
        if self.machine == self.config.machine:
            self.meta["writer_checkpoint"] = label
        self.ctx.record(
            self.ctx.stage,
            "checkpoint",
            detail=label,
            machine=self.machine,
            space=self.space,
            checkpoint=label,
        )

    def fork(self) -> str:
        branch = "review-" + uuid4().hex[:16]
        self.execute(["saos", "checkpoint", "fork", self.space, self.label, branch, "--overlay"])
        with self.ctx.reservation_lock:
            self._forks.setdefault(self.machine, set()).add(branch)
            self.meta["current_activity"] = {
                "detail": f"Created read-only OverlayFS fork /work/{branch}",
                "space": branch,
                "mode": "overlay_fork",
                "member": "",
                "updated_at": time.time(),
            }
        return branch

    def cleanup_forks(self, machine: str | None = None, *, only: str = "") -> None:
        """Best-effort unmount and delete read-only overlay forks using a fresh bounded backend."""
        target = machine or self.config.machine
        if not target:
            return
        with self.ctx.reservation_lock:
            pending = sorted(b for b in self._forks.get(target, ()) if not only or b == only)
        if not pending:
            return
        # Always use a fresh backend without cancel_event so cancelled runs still clean up forks.
        cleanup_backend = SuperagentOSBackend(timeout=10)
        for branch in pending:
            try:
                unmount = cleanup_backend.exec(
                    target, ["saos", "space", "unmount", branch], timeout_sec=10
                )
                if unmount["exit_code"] and "active work" in (
                    unmount.get("stdout", "") + unmount.get("stderr", "")
                ):
                    continue
                deleted = cleanup_backend.exec(
                    target, ["saos", "space", "delete", branch, "--confirm"], timeout_sec=10
                )
                if deleted["exit_code"] == 0:
                    with self.ctx.reservation_lock:
                        self._forks.get(target, set()).discard(branch)
            except Exception:
                continue

    def _read_stream(self, run: str, stream: str, max_bytes: int = 16 * 1024 * 1024) -> str:
        parts: list[str] = []
        offset = 0
        total = 0
        while True:
            page = self.execute(
                [
                    "saos",
                    "output",
                    run,
                    "--stream",
                    stream,
                    "--offset",
                    str(offset),
                    "--limit",
                    "65536",
                ]
            )
            payload = json.loads(page["stdout"])
            if not isinstance(payload, dict) or not isinstance(payload.get("data"), str):
                raise ValueError(f"Malformed saos output page for {run}.")
            if payload.get("log_truncated") is True:
                raise SuperagentOSError(f"Guest {stream} for run {run} exceeded saos log limit.")
            chunk = payload["data"]
            total += len(chunk.encode("utf-8"))
            if total > max_bytes:
                raise SuperagentOSError(f"Guest {stream} for run {run} exceeded 16 MiB.")
            parts.append(chunk)
            next_offset = payload.get("next_offset")
            if next_offset is None:
                return "".join(parts)
            if type(next_offset) is not int or next_offset <= offset:
                raise ValueError(f"Invalid next_offset in saos output for {run}.")
            offset = next_offset

    @contextmanager
    def verifier(self, tree: Path) -> Iterator[None]:
        if self.config.verifier_isolation != "ephemeral_vm" or self.machine != self.config.machine:
            yield
            return
        instance = self.backend.ephemeral_create(network=self.config.network_mode)
        temporary = identifier(instance.get("machine") or instance.get("id"))
        if temporary == self.machine:
            raise ValueError("Disposable verifier must be a different machine.")
        original = self.machine, self.label
        self.machine = temporary
        try:
            self.ctx.record(self.ctx.stage, "ephemeral_create", detail=temporary)
            check_machine(self.backend, temporary, self.config)
            self.backend.push_bundle(temporary, self.space, project_bundle(tree), self.base)
            stage = self.ctx.config.stage(self.ctx.stage)
            if stage.phase == "qa" and not self.ctx.config.checks_only:
                for member in sorted(set(stage.participants + stage.reviewers)):
                    client = CLIENTS[member]
                    ready = self.execute(
                        ["saos", "ready", "--space", self.space, "--agent", client, "--json"]
                    )
                    if json.loads(ready["stdout"]).get("ready") is not True:
                        raise ValueError(
                            f"Provision {client} in the disposable guest image with saos setup."
                        )
            self.save("verify")
            yield
        finally:
            with self.ctx.reservation_lock:
                self._forks.pop(temporary, None)
            self.machine, self.label = original
            self.backend.ephemeral_destroy(temporary)
            self.ctx.record(self.ctx.stage, "ephemeral_destroy", detail=temporary)

    def tracked(
        self,
        member: str,
        argv: list[str],
        timeout: int,
        *,
        write: bool = False,
        stdin: bytes | None = None,
    ) -> dict:
        if stdin is not None:
            raise ValueError("saos exec closes stdin; stage structured payloads in a temp file.")
        space = self.space if write else self.fork()
        machine = self.machine
        try:
            remaining = self.ctx.budget.remaining_timeout(timeout)
            exec_timeout = max(1, min(86400, int(remaining)))
            actor = member or "guest"
            iso_label = "writer space" if write else "read-only OverlayFS fork"
            self._set_activity(
                f"Executing {actor} inside SuperagentOS ({iso_label} /work/{space}) over VSOCK",
                space=space,
                mode="writer" if write else "overlay_fork",
                member=member,
            )
            result = self.backend.exec(
                machine,
                [
                    "saos",
                    "exec",
                    "--space",
                    space,
                    "--track",
                    "--timeout",
                    str(exec_timeout),
                    "--inline",
                    "65536",
                    "--",
                    *argv,
                ],
                space=space,
                timeout_sec=remaining + 15,
            )
            receipt = _receipt(result)
            if receipt.get("tracking_error"):
                raise SuperagentOSError(f"Guest file tracking failed: {receipt['tracking_error']}")
            if "files_changed" not in receipt or type(receipt.get("timed_out")) is not bool:
                raise ValueError("Incomplete saos exec --track receipt.")
            run = identifier(receipt["run"])
            if receipt.get("inline_truncated") is True:
                sizes = receipt.get("bytes") if isinstance(receipt.get("bytes"), dict) else {}
                log_truncated = (
                    receipt.get("log_truncated")
                    if isinstance(receipt.get("log_truncated"), dict)
                    else {}
                )
                for stream in ("stdout", "stderr"):
                    if log_truncated.get(stream) is True:
                        raise SuperagentOSError(
                            f"Guest {stream} for run {run} exceeded saos log limit."
                        )
                    expected = sizes.get(stream)
                    if type(expected) is int and (
                        expected > 65536 or expected > len(result[stream].encode("utf-8"))
                    ):
                        result[stream] = self._read_stream(run, stream)
            stored_receipt = {k: v for k, v in receipt.items() if k not in ("stdout", "stderr")}
            with self.ctx.reservation_lock:
                self.meta["saos_run_ids"].append(run)
                self.ctx.record(
                    self.ctx.stage,
                    "saos_exec",
                    member,
                    run,
                    space=space,
                    machine=machine,
                    receipt=stored_receipt,
                    stderr=result["stderr"],
                )
            trace = self.execute(["saos", "trace", "export", run])
            self.ingest(_trace_rows(trace["stdout"]), member, run)
            self._set_activity(
                f"Exported guest trace from run {run[:8]} ({'writer' if write else 'OverlayFS fork'})",
                space=space,
                mode="trace",
                member=member,
            )
            if receipt.get("timed_out") or result.get("timed_out"):
                label = member.capitalize() if member else "Guest command"
                hint = (
                    " Choose a faster model, lower reasoning effort or increase Time per call."
                    if member in {"grok", "codex", "antigravity", "claude"}
                    else ""
                )
                raise SuperagentOSError(
                    f"{label} timed out after {exec_timeout}s in SuperagentOS.{hint} (run {run})"
                )
            if any(r["exit_code"] for r in (result, receipt)):
                failure = _guest_failure(
                    {**result, "exit_code": receipt["exit_code"] or result["exit_code"]}, member
                )
                raise SuperagentOSError(f"Guest run {run} failed: {failure}")
            if member and not write and _has_file_changes(receipt):
                raise SuperagentOSError("A read-only guest agent modified its fork.")
            return result
        finally:
            if not write:
                # A parallel reviewer may have just created its fork but not
                # yet started saos exec. Only reclaim our own fork here.
                self.cleanup_forks(machine, only=space)

    def ingest(self, rows: list[dict], member: str, run: str = "") -> None:
        with self.ctx.reservation_lock:
            for row in rows:
                self.meta["saos_traces"].append(row)
                self.ctx.record(self.ctx.stage, "saos_trace", member, run, trace=row)

    def agent(self, member: str, prompt: str, cwd: Path, timeout: int, *, write: bool) -> str:
        if write and (
            self.ctx.config.stage(self.ctx.stage).producers != [member]
            or self.ctx.config.stage(self.ctx.stage).kind != "build"
            or self.machine != self.config.machine
        ):
            raise ValueError("Only the authorized build lead can write.")
        commands = WRITABLE_CLI_COMMANDS if write else NATIVE_CLI_COMMANDS
        if member == "superqode":
            # The guest's SuperQode headless runtime uses its own CLI subscription.
            args = [
                "--runtime",
                "codex-cli",
                "--profile",
                "build" if write else "plan",
                "-p",
                prompt,
            ]
        else:
            args = cli_argv(member, commands[member], prompt, self.ctx.config.agent_options)[1:]
            if member == "claude" and not write:
                args.extend(["--permission-mode", "plan"])
        command = ["saos", "agent", "run", CLIENTS[member], "--", *args]
        if member == "antigravity":
            # Headless agy selects file-based OAuth storage (instead of GNOME Keyring)
            # when SSH_TTY is set, and SuperagentOS access.py preserves SSH_TTY.
            command = _agy_command(command, "agy" in self.meta.get("managed_clients", []))
        result = self.tracked(member, command, timeout, write=write)
        if write:
            self.save(f"build-{self.ctx.repair}-{self.ctx.round}")
            frozen = self.backend.pull_diff(self.machine, self.space, self.base)
            patch = frozen.get("diff")
            if not isinstance(patch, str):
                raise ValueError("Missing frozen SuperagentOS diff.")
            _install_patch(cwd, patch, self.base)
            self.meta["writer_diff"] = patch
            self._set_activity(
                f"Pulled frozen diff ({len(frozen.get('files_changed', []))} files) from /work/{self.space}",
                space=self.space,
                mode="pull_diff",
                member=member,
            )
            self.ctx.record(
                self.ctx.stage,
                "pull_diff",
                member,
                self.label,
                checkpoint=self.label,
                files_changed=frozen.get("files_changed", []),
            )
            for label in frozen.get("checkpoints", []):
                if isinstance(label, str) and label not in self.meta["checkpoints"]:
                    self.meta["checkpoints"].append(label)
            self.ingest(_trace_rows(frozen.get("trace_jsonl", "")), member)
        return result["stdout"]
