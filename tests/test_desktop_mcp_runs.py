"""Exercise real Core workers against a loopback model, including phone authorization."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from superqode.desktop_service.service import DesktopService
from test_desktop_background_engine import background  # noqa: F401
from test_desktop_companion import companion, pair  # noqa: F401
from test_desktop_service import desktop, wait_job  # noqa: F401


@pytest.fixture
def model(monkeypatch):
    calls = []

    class Model(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append(body)
            tools = [item["function"]["name"] for item in body.get("tools", [])]
            message = {"role": "assistant", "content": "Harness finished"}
            reason = "stop"
            if len(calls) == 1 and tools:
                name = next((n for n in tools if n in {"write_file", "write"}), "write_file")
                message = {
                    "role": "assistant",
                    "tool_calls": [
                        {
                            "index": 0,
                            "id": "call_1",
                            "type": "function",
                            "function": {
                                "name": name,
                                "arguments": json.dumps({"path": "approved.txt", "content": "ok"}),
                            },
                        }
                    ],
                }
                reason = "tool_calls"
            self.send_response(200)
            stream = body.get("stream")
            self.send_header("Content-Type", "text/event-stream" if stream else "application/json")
            self.end_headers()

            def chunk(data, finish):
                return json.dumps(
                    {
                        "id": "fixture",
                        "model": "gpt-4o-mini",
                        "created": 1,
                        "object": "chat.completion.chunk" if stream else "chat.completion",
                        "choices": [
                            {
                                "index": 0,
                                "delta" if stream else "message": data,
                                "finish_reason": finish,
                            }
                        ],
                    }
                )

            if stream:
                self.wfile.write(
                    f"data: {chunk(message, None)}\n\ndata: {chunk({}, reason)}\n\ndata: [DONE]\n\n".encode()
                )
            else:
                self.wfile.write(chunk(message, reason).encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("OPENAI_API_BASE", f"http://127.0.0.1:{server.server_port}/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "local-fixture")
    monkeypatch.setenv("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    try:
        yield calls
    finally:
        server.shutdown()
        server.server_close()


def issue(service, project):
    service.dispatch("providers.credentials.set", {"provider": "openai", "key": "local-fixture"})
    return service.dispatch(
        "mcp.runs.enable",
        dict(project=project["id"], provider="openai", model="gpt-4o-mini", harness="core"),
    )["token"]


def submit(service, token):
    return service.dispatch(
        "mcp.runs.submit", dict(token=token, prompt="Write approved.txt", request_id="one")
    )


def pending(service, identity, calls):
    for _ in range(300):
        job = service.dispatch("jobs.get", {"id": identity})
        if job["status"] == "needs_approval":
            return job
        if job["status"] != "running":
            break
        time.sleep(0.05)
    pytest.fail(
        str(
            (
                [t["function"]["name"] for t in calls[0].get("tools", [])] if calls else [],
                job["status"],
                job["events"][-4:],
            )
        )
    )


def test_tasks_approval_and_phone(companion, model):
    service, project, root, profile, access = companion
    _, device = pair(access, profile)
    token = issue(service, project)
    task = submit(service, token)
    params = dict(token=token, taskId=task["taskId"])
    job = task["_meta"]["dev.superqode/run"]["job"]
    assert submit(service, token)["taskId"] == task["taskId"]
    with pytest.raises(ValueError, match="already used"):
        service.dispatch("mcp.runs.submit", dict(token=token, prompt="other", request_id="one"))
    assert not (root / "approved.txt").exists()
    assert token not in str(pending(service, job, model))
    snapshot = service.dispatch("mcp.runs.get", params)
    assert snapshot["status"] == "working" and "approval" in snapshot["statusMessage"]
    row = access.rpc(device, "jobs.list", {})[0]
    assert row["mcp_task_id"] == task["taskId"] and row["mcp_events"] > 0
    detail = access.rpc(device, "jobs.get", {"id": job})
    assert detail["mcp_attempt"] == 1 and "_mcp" not in detail["request"]
    with pytest.raises(PermissionError):
        access.rpc(device, "mcp.runs.enable", {})
    with pytest.raises(ValueError, match="Ask"):
        service.dispatch("jobs.session_permission", dict(id=job, mode="full"))
    action = dict(id=job, request_id=detail["pending_request_id"], allow=True)
    with pytest.raises(ValueError, match="each action"):
        service.dispatch("jobs.approve", {**action, "scope": "conversation"})
    access.rpc(device, "jobs.approve", action, "approve-once")
    assert wait_job(service, job)["status"] == "completed"
    assert (root / "approved.txt").read_text().strip() == "ok"
    assert "Harness finished" in str(service.dispatch("mcp.runs.get", params)["result"])
    assert len(model) == 2
    with pytest.raises(ValueError):
        service.dispatch("mcp.runs.cancel", params)
    service.dispatch("mcp.runs.disable", {"project": project["id"]})
    with pytest.raises(ValueError):
        service.dispatch("mcp.runs.get", params)
    new = issue(service, project)
    assert not service.dispatch("mcp.runs.list", {"token": new})["runs"]
    with pytest.raises(ValueError):
        service.dispatch("mcp.runs.get", {**params, "token": new})


def test_cancel_and_restart(desktop, model):
    service, project, root = desktop
    token = issue(service, project)
    task = submit(service, token)
    job = task["_meta"]["dev.superqode/run"]["job"]
    params = dict(token=token, taskId=task["taskId"])
    pending(service, job, model)
    old = service.pending[job]
    service.dispatch("mcp.runs.cancel", params)
    with pytest.raises(ValueError, match="stale"):
        service.dispatch("jobs.approve", dict(id=job, request_id=old, allow=True))
    service.close()
    restarted = DesktopService(service.root)
    try:
        assert restarted.dispatch("mcp.runs.get", params)["status"] == "cancelled"
        assert not (root / "approved.txt").exists()
        # Model the durable state at abrupt power loss before the cancellation commit.
        restarted._write("UPDATE jobs SET status='needs_approval' WHERE id=?", (job,))
    finally:
        restarted.close()
    restarted = DesktopService(service.root)
    try:
        result = restarted.dispatch("mcp.runs.get", params)
        assert "Interrupted" in result["statusMessage"] and len(model) == 1
        assert not restarted.pending and not restarted.processes
        assert submit(restarted, token)["taskId"] == task["taskId"]
        restarted.dispatch(
            "providers.credentials.set", {"provider": "openai", "key": "local-fixture"}
        )
        retry = dict(project=project["id"], job=job, taskId=task["taskId"])
        attempt = restarted.dispatch("mcp.runs.retry", retry)
        assert attempt["taskId"] == task["taskId"] and attempt["createdAt"] == task["createdAt"]
        info = attempt["_meta"]["dev.superqode/run"]
        assert info["attempt"] == 2 and info["job"] != job
        with pytest.raises(ValueError):
            restarted.dispatch("mcp.runs.retry", retry)
        assert wait_job(restarted, info["job"])["status"] == "completed"
        assert restarted.dispatch("mcp.runs.get", params)["status"] == "completed"
    finally:
        restarted.close()


def test_swift_stdio_reconnect(model, background, tmp_path):
    """Exercise the installed Swift SDK server and daemon over their actual wire protocols."""
    import os
    import shutil
    import subprocess
    import sys
    from pathlib import Path
    from test_desktop_background_engine import Client

    build = Path("apps/macos/SwiftMCP/.build/debug/SuperQodeMCP")
    if not build.is_file() and not os.environ.get("SUPERQODE_TASK_HELPER"):
        pytest.skip("Build SuperQodeMCP first")
    if os.environ.get("SUPERQODE_TASK_HELPER"):
        helper = Path(os.environ["SUPERQODE_TASK_HELPER"]).resolve()
    else:
        helper = tmp_path / "MacOS/SuperQodeMCP"
        helper.parent.mkdir()
        shutil.copy2(build, helper)
        runtime = tmp_path / "Resources/runtime"
        runtime.mkdir(parents=True)
        (runtime / "backend").symlink_to(Path("src").resolve())
        (runtime / "python").symlink_to(Path(sys.prefix))
    state, _ = background
    engine = Client(state)
    project = tmp_path / "workspace"
    project.mkdir()
    identity = engine.call("projects.open", {"path": str(project)})["id"]
    engine.call("providers.credentials.set", {"provider": "openai", "key": "local-fixture"})
    grant = engine.call(
        "mcp.runs.enable",
        dict(project=identity, provider="openai", model="gpt-4o-mini", harness="core"),
    )

    def start():
        return subprocess.Popen(
            [str(helper), "--runs"],
            env={
                **os.environ,
                "SUPERQODE_MCP_GRANT": grant["token"],
                "SUPERQODE_MCP_STATE": str(state),
            },
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )

    def call(method, **fields):
        import select

        meta = {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientCapabilities": {
                "extensions": {"io.modelcontextprotocol/tasks": {}}
            },
        }
        proc.stdin.write(
            json.dumps(dict(jsonrpc="2.0", id=1, method=method, params={**fields, "_meta": meta}))
            + "\n"
        )
        proc.stdin.flush()
        assert select.select([proc.stdout], [], [], 15)[0], method
        reply = json.loads(proc.stdout.readline())
        assert "result" in reply, reply
        return reply["result"]

    proc = start()
    try:
        assert "io.modelcontextprotocol/tasks" in str(call("server/discover"))
        assert "run_harness" in str(call("tools/list"))
        task = call(
            "tools/call",
            name="run_harness",
            arguments=dict(prompt="Write approved.txt", request_id="wire"),
        )
        assert task["resultType"] == "task", task
        proc.communicate(timeout=5)
        proc = start()
        params = {"taskId": task["taskId"]}
        for _ in range(30):
            snapshot = call("tasks/get", **params)
            if "approval" in snapshot["statusMessage"]:
                break
            time.sleep(0.15)
        assert "approval" in snapshot["statusMessage"], snapshot
        assert task["taskId"] in str(call("tools/call", name="list_harness_runs"))
        call("tasks/cancel", **params)
        assert call("tasks/get", **params)["status"] == "cancelled"
        assert len(model) == 1
    finally:
        proc.communicate(timeout=5)
        engine.close()
