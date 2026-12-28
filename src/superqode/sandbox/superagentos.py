"""SuperagentOS transports. See docs/saos-control-v1.md for the server contract.

One UTF-8 NDJSON request per private AF_UNIX stream: {protocol:"saos-control/v1",
id:UUID, op, params}. Echo id on every {event:stdout|stderr|progress, data}
(base64 bytes except progress) and on one terminal {ok:true,result} or
{ok:false,error:{code,message}}. Disconnect cancels the operation. No mounts,
host login forwarding or implicit fallbacks to local execution.
"""

from __future__ import annotations

import base64
import io
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tarfile
import time
from typing import Any, Callable, Protocol
from uuid import uuid4

PROTOCOL = "saos-control/v1"
MAX_BYTES = 128 * 1024 * 1024
GUIDANCE = "Open SuperagentOS.app v0.2.0 or later and enable its private control socket."
MACHINE_FIELDS = ("id", "name", "power", "network", "os_version", "cpus", "memory_gib", "disk_gib")
EventHandler = Callable[[str, Any], None]


class Cancellation(Protocol):
    def is_set(self) -> bool: ...


class SuperagentOSError(RuntimeError):
    """Transport or guest operation failed."""


class Cancelled(SuperagentOSError):
    """Closing the connection also stops in-flight guest work."""


def identifier(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}", value):
        raise ValueError("Choose a simple machine ID or Agent Space name (1 to 63 characters).")
    return value


def excluded(path: str) -> bool:
    from superqode.quorum.engine import _is_secret_path

    private = {
        ".git",
        ".superqode",
        ".ssh",
        ".aws",
        ".gnupg",
        ".codex",
        ".claude",
        ".config",
        ".grok",
        ".gemini",
        ".antigravity",
        ".venv",
        "venv",
        "__pycache__",
        "node_modules",
        "auth.json",
        "oauth.json",
        "tokens.json",
        ".git-credentials",
        ".docker",
        ".kube",
    }
    return any(part.lower() in private or _is_secret_path(part) for part in Path(path).parts)


def project_bundle(root: Path) -> bytes:
    """Archive only ordinary, tracked or nonignored files. Never copy a Git history."""
    root = root.resolve(strict=True)
    if (root / ".git").exists():
        output = subprocess.check_output(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=root
        )
        names = sorted(set(os.fsdecode(name) for name in output.split(b"\0") if name))
    else:
        names = []
        for directory, dirs, files in os.walk(root):
            dirs[:] = [name for name in dirs if not excluded(name)]
            if any((Path(directory) / name).is_symlink() for name in dirs):
                raise ValueError("Refusing a symlink in the project snapshot.")
            names.extend(str((Path(directory) / name).relative_to(root)) for name in files)
    names.sort()
    buffer = io.BytesIO()
    total = 0
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name in names:
            if excluded(name):
                continue
            path = root / name
            if path.is_symlink() or path.resolve() != path:
                raise ValueError(f"Refusing symlink in snapshot: {name}")
            if not path.exists():  # Unstaged deletion.
                continue
            if not path.is_file():
                raise ValueError(f"Expected regular file: {name}")
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as source:
                meta = os.fstat(source.fileno())
                total += meta.st_size
                if total > MAX_BYTES:
                    raise ValueError("Project exceeds the 128 MiB snapshot limit.")
                info = tarfile.TarInfo(name)
                info.size = meta.st_size
                info.mode = 0o755 if meta.st_mode & 0o111 else 0o644
                archive.addfile(info, source)
    return buffer.getvalue()


def _remaining(deadline: float, cancel: Cancellation | None) -> float:
    if cancel and cancel.is_set():
        raise Cancelled("SuperagentOS request cancelled.")
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("SuperagentOS request timed out.")
    return min(remaining, 0.1)


def _private(path: Path, kind: Callable[[int], bool]) -> None:
    info = path.lstat()
    if not kind(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise SuperagentOSError(f"Unsafe owner, type or permissions on {path}. Use 0700/0600.")


def _manifests(home: Path) -> list[dict[str, Any]]:
    found = []
    try:
        machines = home / "Machines"
        if home.is_symlink() or machines.is_symlink():
            return []
        for folder in machines.iterdir():
            try:
                path = folder / "machine.json"
                if folder.is_symlink() or not stat.S_ISREG(path.lstat().st_mode):
                    continue
                if path.stat().st_uid != os.getuid() or path.stat().st_size > 65536:
                    continue
                with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as source:
                    row = json.loads(source.read(65537))
                if not isinstance(row, dict):
                    continue
                item = {k: row[k] for k in MACHINE_FIELDS if type(row.get(k)) in (int, str)}
                item.setdefault("id", folder.name)
                item["power"] = "unknown"
                found.append(item)
            except (OSError, ValueError, RecursionError):
                continue
    except OSError:
        pass
    return found


class SuperagentOSBackend:
    """Synchronous and thread-safe. Each operation owns its connection or child."""

    def __init__(
        self,
        socket_path: str | Path | None = None,
        *,
        transport: str | None = None,
        vm_cli: str | None = None,
        timeout: float = 30,
        cancel_event: Cancellation | None = None,
    ) -> None:
        self.home = Path.home() / "Library/Application Support/SuperagentOS"
        override = socket_path or os.getenv("SAOS_MAC_CONTROL_SOCK")
        self.socket_path = Path(override or self.home / "control.sock").expanduser()
        self.vm_cli = vm_cli or os.getenv("SAOS_VM_CLI", "saos-vm")
        self.transport = (
            transport
            or os.getenv("SAOS_TRANSPORT")
            or (
                "saos-vm"
                if not override
                and (vm_cli or (sys.platform.startswith("linux") and shutil.which(self.vm_cli)))
                else "socket"
            )
        )
        if self.transport not in {"socket", "saos-vm", "saos-mac"}:
            raise ValueError("SAOS_TRANSPORT must be socket, saos-mac or saos-vm.")
        self.timeout = timeout
        self.cancel_event = cancel_event

    def discover(self) -> dict[str, Any]:
        try:
            available = stat.S_ISSOCK(self.socket_path.lstat().st_mode)
        except OSError:
            available = False
        result = dict(connected=False, transport=self.transport, control_socket_available=available)
        try:
            version = self.ping()
            machines = self.list_machines()
            return {
                **result,
                **version,
                "connected": True,
                "machines": machines,
                "installed_machines": machines,
                "guidance": "",
            }
        except (OSError, SuperagentOSError, ValueError) as exc:
            if isinstance(exc, ConnectionError) and self.transport == "socket":
                exc = SuperagentOSError(f"{exc}. {GUIDANCE}")
            items = _manifests(self.home)
            if not items and self.socket_path.parent != self.home:
                items = _manifests(self.socket_path.parent)
            return {**result, "guidance": str(exc), "machines": items, "installed_machines": items}

    def ping(self) -> dict[str, Any]:
        response = self.request("ping")
        if response.get("protocol") != PROTOCOL:
            raise SuperagentOSError(f"Expected {PROTOCOL}. {GUIDANCE}")
        return response

    def list_machines(self) -> list[dict[str, Any]]:
        rows = self.request("list").get("machines")
        if not isinstance(rows, list) or not all(isinstance(m, dict) for m in rows):
            raise SuperagentOSError("Invalid machine list.")
        return rows

    def status(self, machine: str) -> dict[str, Any]:
        return self.request("status", machine=machine)

    def start(self, machine: str) -> dict[str, Any]:
        return self.request("start", machine=machine, timeout=120)

    def stop(self, machine: str) -> dict[str, Any]:
        return self.request("stop", machine=machine)

    def exec(
        self,
        machine: str,
        argv: list[str],
        *,
        space: str = "",
        cwd: str = "",
        env: dict[str, str] | None = None,
        stdin: bytes | None = None,
        timeout_sec: float | None = None,
        on_event: EventHandler | None = None,
    ) -> dict[str, Any]:
        if not argv or not all(isinstance(arg, str) and "\0" not in arg for arg in argv):
            raise ValueError("Expected an argument vector.")
        params: dict[str, Any] = dict(machine=machine, argv=argv, stream=True)
        if space:
            params.update(space=identifier(space), cwd=cwd or f"/work/{space}")
        elif cwd:
            params["cwd"] = cwd
        if env:
            params["env"] = env
        if stdin is not None:
            params["stdin_b64"] = base64.b64encode(stdin).decode()
        timeout = timeout_sec if timeout_sec is not None else self.timeout
        result = self.request(
            "exec", timeout=timeout, timeout_sec=timeout, on_event=on_event, **params
        )
        if type(result.get("exit_code")) is not int:
            raise SuperagentOSError("Missing guest exit code.")
        return result

    def push_bundle(self, machine: str, space: str, bundle: bytes, base_ref: str = "") -> dict:
        return self.request(
            "push_bundle",
            machine=machine,
            space=identifier(space),
            bundle_b64=base64.b64encode(bundle).decode(),
            **({"base_ref": base_ref} if base_ref else {}),
        )

    def pull_diff(self, machine: str, space: str, base_ref: str = "") -> dict:
        return self.request(
            "pull_diff",
            machine=machine,
            space=identifier(space),
            **({"base_ref": base_ref} if base_ref else {}),
        )

    def ephemeral_create(self, network: str = "offline", **options: Any) -> dict:
        if network not in ("offline", "nat"):
            raise ValueError("Unsupported SuperagentOS network mode.")
        return self.request("ephemeral_create", network=network, timeout=120, **options)

    def ephemeral_destroy(self, machine: str) -> dict:
        # Cleanup must still run after a cancellation.
        return self.request("ephemeral_destroy", machine=machine, timeout=120)

    def request(
        self,
        op: str,
        *,
        timeout: float | None = None,
        on_event: EventHandler | None = None,
        **params: Any,
    ) -> dict[str, Any]:
        if "machine" in params:
            identifier(params["machine"])
        if "env" in params:
            env = params["env"]
            if not isinstance(env, dict) or any(
                key not in {"LANG", "LC_ALL", "TERM", "NO_COLOR"}
                or not isinstance(value, str)
                or "\0" in value
                for key, value in env.items()
            ):
                raise ValueError("Only explicit terminal and locale variables may enter the guest.")
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        cancel = None if op == "ephemeral_destroy" else self.cancel_event
        _remaining(deadline, cancel)
        if self.transport == "saos-vm":
            return self._vm(op, params, deadline, cancel, on_event)
        rid = str(uuid4())
        body = (json.dumps(dict(protocol=PROTOCOL, id=rid, op=op, params=params)) + "\n").encode()
        streams = {"stdout": bytearray(), "stderr": bytearray()}

        def consume(line: bytes) -> dict | None:
            frame = json.loads(line)
            if not isinstance(frame, dict) or frame.get("id") != rid:
                raise SuperagentOSError("Mismatched SuperagentOS response ID.")
            event = frame.get("event")
            if event in ("stdout", "stderr", "progress"):
                data = frame.get("data")
                if event != "progress":
                    if not isinstance(data, str):
                        raise SuperagentOSError("Expected a base64 stream chunk.")
                    data = base64.b64decode(data, validate=True)
                    streams[event].extend(data)
                if on_event:
                    on_event(event, data)
                return None
            if frame.get("ok") is False and isinstance(frame.get("error"), dict):
                error = frame["error"]
                raise SuperagentOSError(f"{error.get('code')}: {error.get('message')}")
            if frame.get("ok") is not True or not isinstance(frame.get("result"), dict):
                raise SuperagentOSError("Malformed SuperagentOS terminal response.")
            result = frame["result"]
            if op == "exec":
                result.update({k: v.decode("utf-8", "replace") for k, v in streams.items()})
            return result

        if self.transport == "saos-mac":
            code, out, _ = self._process(["saos-mac", "control"], body, deadline, cancel)
            for line in out.splitlines():
                if (answer := consume(line)) is not None and code == 0:
                    return answer
            raise SuperagentOSError("saos-mac control failed.")
        try:
            _private(self.socket_path, stat.S_ISSOCK)
            _private(self.socket_path.parent, stat.S_ISDIR)
        except FileNotFoundError as exc:
            raise SuperagentOSError(GUIDANCE) from exc
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            sock.settimeout(_remaining(deadline, cancel))
            sock.connect(str(self.socket_path))
            pending = memoryview(body)
            while pending:
                sock.settimeout(_remaining(deadline, cancel))
                try:
                    count = sock.send(pending)
                except socket.timeout:
                    continue
                if not count:
                    raise SuperagentOSError("Control socket closed while sending.")
                pending = pending[count:]
            buffer = bytearray()
            size = 0
            while True:
                sock.settimeout(_remaining(deadline, cancel))
                try:
                    chunk = sock.recv(65536)
                except socket.timeout:
                    continue
                if not chunk:
                    raise SuperagentOSError("Control socket closed before terminal response.")
                size += len(chunk)
                if size > MAX_BYTES:
                    raise SuperagentOSError("Response exceeds 128 MiB.")
                buffer.extend(chunk)
                while (end := buffer.find(b"\n")) >= 0:
                    answer = consume(bytes(buffer[:end]))
                    del buffer[: end + 1]
                    if answer is not None:
                        return answer

    @staticmethod
    def _process(
        args: list[str], data: bytes, deadline: float, cancel: Cancellation | None
    ) -> tuple[int, bytes, bytes]:
        from superqode.providers.subscription_env import subscription_child_env

        env, _ = subscription_child_env(
            "", {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "USER") if k in os.environ}
        )
        pending: bytes | None = data
        with subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
            env=env,
        ) as proc:
            try:
                while True:
                    wait = _remaining(deadline, cancel)
                    try:
                        out, err = proc.communicate(pending, timeout=wait)
                        return proc.returncode, out, err
                    except subprocess.TimeoutExpired:
                        pending = None
            finally:
                if proc.poll() is None:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass

    def _vm(
        self,
        op: str,
        p: dict,
        deadline: float,
        cancel: Cancellation | None,
        on_event: EventHandler | None,
    ) -> dict[str, Any]:
        from .saos_vm import vm_request

        def run(args: list[str], data: bytes = b"") -> tuple[int, bytes, bytes]:
            return self._process([self.vm_cli, *args], data, deadline, cancel)

        return vm_request(op, p, run, on_event, self.vm_cli)
