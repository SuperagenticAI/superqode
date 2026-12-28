"""A real framed, threaded Unix socket and independent on-disk guest spaces."""

import base64
import io
import json
import os
from pathlib import Path
import shutil
import socketserver
import subprocess
import sys
import tarfile
import tempfile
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
        self.outputs = {}
        self.unmounted = []
        self.deleted_spaces = []
        self.exec_timeouts = []
        self.busy_unmount_once = False
        self.large_proposal = False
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
        if args[:3] == ["python3", "-I", "-c"]:
            tmp_dir = machine / ".tmp"
            tmp_dir.mkdir(parents=True, exist_ok=True)
            stdin_data = base64.b64decode(p["stdin_b64"]) if "stdin_b64" in p else b""
            proc = subprocess.run(
                [sys.executable, *args[1:]],
                input=stdin_data,
                cwd=machine,
                env={"PATH": os.environ["PATH"], "HOME": str(machine), "TMPDIR": str(tmp_dir)},
                capture_output=True,
                timeout=15,
            )
            return proc.stdout, proc.stderr, proc.returncode
        if args[:2] == ["saos", "ready"]:
            assert args[-1] == "--json"
            if args[2:4] == ["--space", args[3]] and len(args) == 7:
                space, client = args[3], args[5]
                assert args[4] == "--agent"
                if not (machine / space).is_dir():
                    return (
                        json.dumps(
                            dict(
                                schema=1,
                                ready=False,
                                checks=[dict(name="space", status="unavailable")],
                            )
                        ).encode(),
                        b"",
                        1,
                    )
            else:
                assert len(args) == 5 and args[2] == "--agent"
                client = args[3]
            ok = client not in self.missing
            return json.dumps(dict(schema=1, ready=ok)).encode(), b"", 0 if ok else 1
        if args[:3] == ["saos", "checkpoint", "save"]:
            shutil.copytree(machine / args[3], machine / args[4])
            return b"", b"", 0
        if args[:3] == ["saos", "checkpoint", "fork"]:
            assert args[-1] == "--overlay"
            shutil.copytree(machine / args[4], machine / args[5])
            return b"", b"", 0
        if args[:3] == ["saos", "space", "unmount"]:
            branch = args[3]
            if self.busy_unmount_once:
                self.busy_unmount_once = False
                return (
                    json.dumps({"error": "active work or maintenance in progress"}).encode(),
                    b"",
                    2,
                )
            self.unmounted.append(branch)
            return json.dumps({"path": f"/work/{branch}"}).encode(), b"", 0
        if args[:3] == ["saos", "space", "delete"]:
            branch = args[3]
            assert args[4:] == ["--confirm"]
            shutil.rmtree(machine / branch, ignore_errors=True)
            self.deleted_spaces.append(branch)
            return json.dumps({"deleted": f"/work/{branch}"}).encode(), b"", 0
        if args[:2] == ["saos", "output"]:
            run = args[2]
            opts = dict(zip(args[3::2], args[4::2]))
            stream = opts["--stream"]
            offset = int(opts["--offset"])
            limit = int(opts["--limit"])
            assert 1 <= limit <= 65536
            raw = self.outputs[run][stream]
            chunk = raw[offset : offset + limit]
            next_offset = offset + len(chunk) if offset + len(chunk) < len(raw) else None
            payload = dict(
                data=chunk.decode("utf-8", "replace"),
                next_offset=next_offset,
                log_truncated=False,
            )
            return (json.dumps(payload, sort_keys=True) + "\n").encode(), b"", 0
        if args[:3] == ["saos", "trace", "export"]:
            return (json.dumps(dict(event="finished", run=args[-1])) + "\n").encode(), b"", 0
        assert args[:2] == ["saos", "exec"] and "--" in args
        assert "stdin_b64" not in p
        sep = args.index("--")
        flags_in = args[2:sep]
        cmd = args[sep + 1 :]
        assert "--track" in flags_in
        space_val = flags_in[flags_in.index("--space") + 1]
        assert space_val == p["space"] and p["cwd"] == "/work/" + p["space"]
        timeout_val = int(flags_in[flags_in.index("--timeout") + 1])
        inline_val = int(flags_in[flags_in.index("--inline") + 1])
        assert 1 <= timeout_val <= 86400 and 0 <= inline_val <= 65536
        self.exec_timeouts.append(timeout_val)
        tree = machine / p["space"]
        run = uuid4().hex
        changes = {"added": [], "removed": [], "modified": []}
        code = 0
        err = b""
        if cmd[:4] == ["python3", "-I", "-m", "superqode.quorum.guest_checks"]:
            assert "a + b" in (tree / "app.py").read_text()
            if self.fail_check:
                raise ValueError("guest verifier offline")
            proc = subprocess.run(
                [sys.executable, *cmd[1:]],
                stdin=subprocess.DEVNULL,
                cwd=tree,
                env={"PATH": os.environ["PATH"], "HOME": str(machine)},
                capture_output=True,
                timeout=25,
            )
            out, err, code = proc.stdout, proc.stderr, proc.returncode
        else:
            if cmd[:2] == ["env", "SSH_TTY=vsock"]:
                cmd = cmd[2:]
            assert cmd[:3] == ["saos", "agent", "run"] and cmd[4] == "--"
            client, flags = cmd[3], cmd[5:]
            self.agents.append((client, flags, p["space"], p["machine"]))
            if self.hold:
                self.started.set()
                self.release.wait(10)
            if p["space"] == "quorum":
                self.writes += 1
                changes["modified"].append("app.py")
                operator = "*" if self.reject_once and self.writes == 1 else "+"
                (tree / "app.py").write_text(f"def add(a, b):\n    return a {operator} b\n")
                out = b"Updated app.py"
            else:
                if self.mutate_reader:
                    changes["added"].append("unexpected")
                prompt = max(flags, key=len)
                if "one participant in an automated" in prompt:
                    body = f"{client} proposal"
                    if self.large_proposal:
                        body += "\n" + ("P" * 70000) + "\nEND_LARGE_PROPOSAL"
                    out = body.encode()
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
        self.outputs[run] = {"stdout": out, "stderr": err}
        receipt = dict(
            run=run,
            exit_code=code,
            duration_ms=3,
            timed_out=False,
            files_changed=changes,
            change_count=sum(len(v) for v in changes.values()),
            bytes={"stdout": len(out), "stderr": len(err)},
            inline_truncated=(len(out) > inline_val or len(err) > inline_val),
            log_truncated={"stdout": False, "stderr": False},
            stdout=out[:inline_val].decode("utf-8", "replace"),
            stderr=err[:inline_val].decode("utf-8", "replace"),
        )
        return (json.dumps(receipt, sort_keys=True) + "\n").encode(), b"", code


@pytest.fixture
def control(monkeypatch):
    # macOS caps AF_UNIX socket paths at 104 bytes; keep the mock dir short under /tmp.
    root = Path(tempfile.mkdtemp(prefix="sq-", dir="/tmp"))
    root.chmod(0o700)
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
        shutil.rmtree(root, ignore_errors=True)
