"""A real framed, threaded Unix socket and independent on-disk guest spaces."""

import base64
import io
import json
import os
import shutil
import socketserver
import subprocess
import sys
import tarfile
import threading
from uuid import UUID, uuid4

import pytest

from superqode.quorum.rubric import get_phase_rubric
from test_quorum_workflow import _ballot, _git

PROTOCOL = "saos-control/v1"


class ControlHandler(socketserver.StreamRequestHandler):
    def handle(self):
        server = self.server
        message = json.loads(self.rfile.readline())
        assert set(message) == {"protocol", "id", "op", "params"}
        assert message["protocol"] == PROTOCOL
        rid = str(UUID(message["id"]))
        server.requests.append(message)
        p = message["params"]

        def send(**fields):
            line = (json.dumps({"id": rid, **fields}) + "\n").encode()
            self.wfile.write(line[:13])
            self.wfile.write(line[13:])

        if p.get("argv") == ["wait"] or (
            server.wait_for_verifier
            and p.get("machine") == "disposable"
            and p.get("argv", [])[:2] == ["saos", "exec"]
        ):
            server.started.set()
            if not self.rfile.read(1):
                server.disconnected.set()
            return
        if p.get("argv") == ["wrong-id"]:
            send(id="wrong", ok=True, result={})
            return
        try:
            if message["op"] == "exec":
                send(event="progress", data={"phase": "started"})
                out, err, code = server.execute(p)
                for name, data in [("stdout", out), ("stderr", err)]:
                    for chunk in (data[:2], data[2:]):
                        if chunk:
                            send(event=name, data=base64.b64encode(chunk).decode())
                result = dict(exit_code=code, duration_ms=2, timed_out=False)
            else:
                result = server.operation(message["op"], p)
        except Exception as exc:
            send(ok=False, error=dict(code="mock_failure", message=str(exc)))
        else:
            send(ok=True, result=result)


class ControlServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, root):
        self.root = root
        self.path = root / "control.sock"
        super().__init__(str(self.path), ControlHandler)
        self.path.chmod(0o600)
        self.requests = []
        self.agents = []
        self.archives = []
        self.missing = set()
        self.destroyed = []
        self.machine = dict(
            id="dev",
            name="Debian",
            power="running",
            network="offline",
            os_version="0.6.1",
            cpus=4,
            memory_gib=8,
            disk_gib=32,
        )
        self.disconnected = threading.Event()
        self.started = threading.Event()
        self.release = threading.Event()
        self.hold = False
        self.fail_check = False
        self.wait_for_verifier = False
        self.mutate_reader = False
        self.reject_once = False
        self.writes = 0

    def operation(self, op, p):
        if op == "ping":
            return dict(protocol=PROTOCOL, app_version="0.2.0", os_version="0.6.1")
        if op == "list":
            return dict(machines=[self.machine])
        if op == "ephemeral_create":
            assert p["network"] == self.machine["network"]
            return {"machine": "disposable"}
        machine = p["machine"]
        if op == "ephemeral_destroy":
            self.destroyed.append(machine)
            shutil.rmtree(self.root / machine)
            return {}
        if op in ("start", "stop"):
            self.machine["power"] = "running" if op == "start" else "stopped"
            return {}
        if op == "status":
            return {**self.machine, "id": machine}
        tree = self.root / machine / p["space"]
        if op == "push_bundle":
            tree.mkdir(parents=True)
            with tarfile.open(
                fileobj=io.BytesIO(base64.b64decode(p["bundle_b64"])), mode="r:gz"
            ) as archive:
                self.archives.append(archive.getnames())
                assert all(item.isfile() for item in archive)
                archive.extractall(tree, filter="data")
            _git(tree, "init", "-q")
            _git(tree, "add", "-f", ".")
            _git(
                tree,
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@localhost",
                "commit",
                "-qm",
                "base",
            )
            return {}
        if op == "pull_diff":
            diff = subprocess.check_output(
                ["git", "diff", "--no-renames", "HEAD"], cwd=tree
            ).decode()
            return dict(
                diff=diff,
                files_changed=["app.py"],
                checkpoints=[],
                trace_jsonl='{"event":"freeze"}\n',
            )
        raise ValueError(op)

    def execute(self, p):
        args = p["argv"]
        assert "env" not in p
        machine = self.root / p["machine"]
        if args == ["stream"]:
            return b"a\xc3\xa9", b"diagnostic", 0
        if args[:2] == ["saos", "ready"]:
            assert args[2:5] == ["--space", "quorum", "--agent"] and args[-1] == "--json"
            return json.dumps(dict(ready=args[5] not in self.missing)).encode(), b"", 0
        if args[:3] == ["saos", "checkpoint", "save"]:
            shutil.copytree(machine / args[3], machine / args[4])
            return b"", b"", 0
        if args[:3] == ["saos", "checkpoint", "fork"]:
            assert args[-1] == "--overlay"
            shutil.copytree(machine / args[4], machine / args[5])
            return b"", b"", 0
        if args[:3] == ["saos", "trace", "export"]:
            return (json.dumps(dict(event="finished", run=args[-1])) + "\n").encode(), b"", 0
        assert args[:6] == ["saos", "exec", "--space", p["space"], "--track", "--"]
        assert p["cwd"] == "/work/" + p["space"]
        tree = machine / p["space"]
        run = "r-" + uuid4().hex[:7]
        changes = []
        code = 0
        err = b""
        if args[6:] == ["python3", "-I", "-m", "superqode.quorum.guest_checks"]:
            assert "a + b" in (tree / "app.py").read_text()
            if self.fail_check:
                raise ValueError("guest verifier offline")
            proc = subprocess.run(
                [sys.executable, *args[7:]],
                input=base64.b64decode(p["stdin_b64"]),
                cwd=tree,
                env={"PATH": os.environ["PATH"], "HOME": str(machine)},
                capture_output=True,
                timeout=25,
            )
            out, err, code = proc.stdout, proc.stderr, proc.returncode
        else:
            assert args[6:9] == ["saos", "agent", "run"] and args[10] == "--"
            client, flags = args[9], args[11:]
            self.agents.append((client, flags, p["space"], p["machine"]))
            if self.hold:
                self.started.set()
                self.release.wait(10)
            if p["space"] == "quorum":
                self.writes += 1
                changes = ["app.py"]
                operator = "*" if self.reject_once and self.writes == 1 else "+"
                (tree / "app.py").write_text(f"def add(a, b):\n    return a {operator} b\n")
                out = b"Updated app.py"
            else:
                if self.mutate_reader:
                    changes = ["unexpected"]
                prompt = max(flags, key=len)
                if "one participant in an automated" in prompt:
                    out = f"{client} proposal".encode()
                elif "lead/synthesizer" in prompt:
                    out = b"Consolidated."
                elif self.reject_once and "a * b" in (tree / "app.py").read_text():
                    out = _ballot(
                        "REQUEST_CHANGES",
                        [dict(severity="high", location="app.py:2", rationale="wrong operator")],
                    ).encode()
                else:
                    out = _ballot(
                        criteria={
                            c.id: "MET"
                            for phase in ["plan", "build", "qa"]
                            for c in get_phase_rubric(phase)
                        }
                    ).encode()
        receipt = json.dumps(
            dict(run=run, exit_code=code, duration_ms=3, timed_out=False, files_changed=changes)
        )
        return out, err + b"\n" + receipt.encode() + b"\n", code


@pytest.fixture
def control(tmp_path, monkeypatch):
    root = tmp_path / "s"
    root.mkdir(mode=0o700)
    server = ControlServer(root)
    monkeypatch.setenv("SAOS_MAC_CONTROL_SOCK", str(server.path))
    monkeypatch.delenv("SAOS_TRANSPORT", raising=False)
    thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.release.set()
        server.shutdown()
        server.server_close()
        thread.join()
