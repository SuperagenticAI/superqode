"""Opt-in local PTY owner. UNIX socket in a private folder, no TCP listener."""

import json
import os
import secrets
import select
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from superqode.desktop_service.ownership import Lease

from .store import directory, ident, read, save


def _address(root, id):
    return directory(root) / "terminals" / (ident(id) + ".json")


def _call(path, params):
    address = read(path)
    if address.get("exit") is not None:
        return address
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(3)
        try:
            client.connect(address["path"])
        except OSError as exc:
            raise ValueError("Terminal transport lost. Reconnect before sending input.") from exc
        client.sendall(json.dumps(params).encode() + b"\n")
        result = json.loads(client.makefile("rb").readline(600000))
        if "error" in result:
            raise ValueError(result["error"])
        return result


def terminal(root, p):
    if os.name == "nt":
        raise ValueError("Persistent terminals require a macOS or Linux host.")
    op = p.get("op", "list")
    folder = directory(root) / "terminals"
    if op == "list":
        return dict(items=[dict(id=f.stem, **read(f)) for f in folder.glob("*.json")])
    id = ident(p["id"])
    path = _address(root, id)
    if op == "new":
        lease = Lease(path.with_suffix(".lock"))
        try:
            if path.exists():
                raise ValueError("This terminal already exists. Attach to it.")
            env = {
                k: v
                for k, v in os.environ.items()
                if k
                in {
                    "HOME",
                    "LANG",
                    "PATH",
                    "USER",
                    "SHELL",
                    "TMPDIR",
                    "SUPERQODE_STATE_ROOT",
                    "SUPERQODE_STATE_DIR",
                }
            }
            env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])
            proc = subprocess.Popen(
                [sys.executable, "-m", "superqode.desk.terminal", str(root), id],
                env=env,
                cwd=env["HOME"],
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            import threading

            threading.Thread(target=proc.wait, daemon=True).start()
            for _ in range(80):
                if path.exists():
                    break
                if proc.poll() is not None:
                    raise ValueError("Terminal owner stopped during launch.")
                time.sleep(0.05)
            else:
                raise ValueError("Check terminal status before retrying.")
        finally:
            lease.close()
        return _call(path, dict(op="attach"))
    return _call(path, p)


def serve(root, id):
    import fcntl
    import pty
    import termios

    path = _address(root, id)
    owner = Lease(path.with_suffix(".owner"))
    with (
        tempfile.TemporaryDirectory(prefix="sqpty-", dir="/tmp") as folder,
        socket.socket(socket.AF_UNIX) as server,
    ):
        address = folder + "/io"
        server.bind(address)
        server.listen(4)
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
        child = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import os; os.setsid(); os.login_tty(0); os.execv('/bin/sh',['sh','-i'])",
            ],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            cwd=root,
            env={
                k: v
                for k, v in dict(os.environ, TERM="xterm-256color").items()
                if k != "PYTHONPATH"
            },
        )
        os.close(slave)
        created = time.time()
        save(path, dict(path=address, pid=child.pid, created=created))
        holder = ""
        until = 0
        seq = 0
        history = b""
        offset = 0
        last = time.monotonic()
        gap = False
        try:
            while child.poll() is None:
                if time.monotonic() - last > 30:
                    gap = True
                last = time.monotonic()
                ready, _, _ = select.select([master, server], [], [], 1)
                if master in ready:
                    try:
                        chunk = os.read(master, 32768)
                    except OSError:
                        break
                    if not chunk:
                        break
                    history = (history + chunk)[-65536:]
                    offset += len(chunk)
                if server not in ready:
                    continue
                with server.accept()[0] as client:
                    client.settimeout(2)
                    try:
                        p = json.loads(client.makefile("rb").readline(32000))
                        op = p["op"]
                        if op == "attach":
                            if holder and time.monotonic() < until:
                                raise ValueError(
                                    "Another window has this terminal. Detach there first."
                                )
                            holder = secrets.token_hex(24)
                            seq = 0
                            previous = None
                        elif not holder or holder != p.get("lease") or time.monotonic() >= until:
                            raise ValueError("Attach again. No input was replayed.")
                        if op == "input":
                            request = int(p["seq"])
                            if request == seq + 1:
                                data = p["text"].encode()
                                if not 0 < len(data) <= 4096:
                                    raise ValueError("Send at most 4096 bytes.")
                                seq = request
                                previous = data
                                if os.write(master, data) != len(data):
                                    raise ValueError(
                                        "Partial input. Inspect the terminal before continuing."
                                    )
                            elif request != seq or previous != p["text"].encode():
                                raise ValueError("Unexpected input sequence.")
                        if op == "close":
                            os.killpg(child.pid, signal.SIGHUP)
                        if op == "detach":
                            holder = ""
                        until = time.monotonic() + 20
                        start = max(0, min(offset, int(p.get("cursor", 0))))
                        result = dict(
                            pid=child.pid,
                            lease=holder,
                            seq=seq,
                            cursor=offset,
                            text=history[max(0, start - offset + len(history)) :].decode(
                                errors="replace"
                            ),
                            truncated=start < offset - len(history),
                            wake_gap=gap,
                        )
                        gap = False
                    except (KeyError, ValueError, TypeError, OSError) as exc:
                        result = dict(error=str(exc))
                    try:
                        client.sendall(json.dumps(result).encode() + b"\n")
                    except OSError:
                        pass
        finally:
            os.close(master)
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            save(
                path, dict(pid=child.pid, exit=child.returncode, created=created, ended=time.time())
            )
            owner.close()


if __name__ == "__main__":
    serve(Path(sys.argv[1]), sys.argv[2])
