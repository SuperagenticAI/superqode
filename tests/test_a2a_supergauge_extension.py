"""Wire-level checks for the independent SuperGauge profile."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from superqode.a2a.client import A2AClient, A2AClientError
from superqode.a2a.server import A2AServer, A2AServerConfig
from superqode.a2a.supergauge import URI, digest, process
from superqode.harness import DirectPythonHarnessAdapter, HarnessProtocolController
from superqode.harness.store import MemoryHarnessStore


def _server(tmp_path, enabled=True):
    async def no_execution(message, session):
        raise AssertionError("The extension must not dispatch harness execution")

    controller = HarnessProtocolController(
        [DirectPythonHarnessAdapter("test", no_execution)], store=MemoryHarnessStore()
    )
    return A2AServer(
        controller,
        A2AServerConfig(
            supergauge_extension_enabled=enabled,
            provider="test",
            model="test",
            task_store_path=None,
            working_directory=tmp_path,
        ),
    )


def _record():
    return json.loads((Path(__file__).parent / "fixtures/gauge-app-verification.json").read_text())[
        0
    ]["record"]


@pytest.mark.parametrize("binding", ["rest", "rpc", "stream"])
def test_profile_discovery_activation_and_exchange(tmp_path, binding):
    client = TestClient(_server(tmp_path).app)
    card = client.get("/.well-known/agent-card.json").json()
    assert card["capabilities"]["extensions"][0]["uri"] == URI
    record_json = json.dumps(_record())
    params = {
        "message": {
            "messageId": "audit-1",
            "role": "ROLE_USER",
            "extensions": [URI],
            "parts": [{"data": {"operation": "exchange-record", "recordJson": record_json}}],
        }
    }
    headers = {"A2A-Version": "1.0", "A2A-Extensions": URI}
    path = "/"
    body = {"jsonrpc": "2.0", "method": "SendMessage", "id": "1", "params": params}
    if binding == "rest":
        path, body = "/message:send", params
    elif binding == "stream":
        body["method"] = "SendStreamingMessage"
    response = client.post(path, json=body, headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["A2A-Extensions"] == URI
    if binding == "stream":
        events = [
            json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")
        ]
        artifacts = [
            event["result"]["artifactUpdate"]["artifact"]
            for event in events
            if "artifactUpdate" in event.get("result", {})
        ]
    else:
        task = response.json()["result"]["task"] if binding == "rpc" else response.json()["task"]
        artifacts = task["artifacts"]
    assert len(artifacts) == 1
    assert artifacts[0]["extensions"] == [URI]
    data = artifacts[0]["parts"][0]["data"]
    assert data["recordJson"] == record_json
    assert data["authorizationGranted"] is False
    assert data["checks"]["signature"] == "notChecked"


def test_profile_is_opt_in_and_unknown_versions_not_activated(tmp_path):
    client = TestClient(_server(tmp_path, enabled=False).app)
    assert "extensions" not in client.get("/.well-known/agent-card.json").json()["capabilities"]
    enabled = TestClient(_server(tmp_path).app)
    response = enabled.post("/message:send", headers={"A2A-Extensions": URI}, json={})
    assert response.status_code == 400
    assert "A2A-Extensions" not in response.headers


def test_audit_distinguishes_manifest_binding_and_signature():
    record = _record()
    manifest = {
        "candidate_digest": record["subject"]["candidate"]["digest"],
        "config_digest": record["verification"]["config_digest"],
    }
    record["verification"]["evidence_manifest_digest"] = digest(manifest)
    payload = {"operation": "audit-record", "record": record, "manifest": manifest}
    result = process(payload)
    assert result["checks"]["manifestDigest"] == "pass"
    manifest["candidate_digest"] = "sha256:" + "b" * 64
    result = process(payload)
    assert result["checks"]["manifestDigest"] == "fail"
    assert result["bindingFailures"]
    assert result["authorizationGranted"] is False


@pytest.mark.asyncio
async def test_client_helper_preserves_artifact_extensions(tmp_path):
    server = _server(tmp_path)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app)) as http:
        async with A2AClient("http://testserver", http_client=http) as client:
            task = await client.send_supergauge_record(_record(), operation="exchange-record")
            assert task.artifacts[0].extensions == [URI]
            assert json.loads(task.artifacts[0].parts[0].data["recordJson"]) == _record()


@pytest.mark.asyncio
async def test_client_refuses_unconfirmed_activation():
    from superqode.a2a.supergauge import declaration

    def handle(request):
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "name": "test",
                    "supportedInterfaces": [
                        {
                            "url": "https://example.com",
                            "protocolBinding": "HTTP+JSON",
                            "protocolVersion": "1.0",
                        }
                    ],
                    "capabilities": {"extensions": [declaration()]},
                },
            )
        return httpx.Response(
            200,
            json={
                "message": {"messageId": "reply", "role": "ROLE_AGENT", "parts": [{"text": "ok"}]}
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http:
        async with A2AClient("https://example.com", http_client=http) as client:
            with pytest.raises(A2AClientError, match="confirm"):
                await client.send_supergauge_record(_record())


def test_independent_node_consumer(tmp_path):
    import shutil
    import socket
    import subprocess
    import threading
    import time
    import uvicorn

    node = shutil.which("node")
    if not node:
        pytest.skip("Node is not installed")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    server = _server(tmp_path)
    server.config.url = origin
    # Rebuild to advertise the actual interface URL.
    app = server._build_app()
    listener = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=listener.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 10
        while not listener.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert listener.started
        record_path = tmp_path / "record.json"
        record_path.write_text(json.dumps(_record()) + "\n")
        script = Path(__file__).parents[1] / "examples/a2a/supergauge-client.mjs"
        result = subprocess.run(
            [node, str(script), origin, str(record_path)],
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert json.loads(result.stdout)["recordPreserved"] is True
    finally:
        listener.should_exit = True
        thread.join(timeout=5)


def test_local_health_and_audit_report_checker_provenance(tmp_path):
    from superqode import __version__
    from superqode.gauge.version import CHECKER_VERSION, CHECKER_SOURCE_COMMIT

    client = TestClient(_server(tmp_path).app)
    health = client.get("/health").json()
    assert health["superqode_version"] == __version__
    assert health["supergauge_checker_version"] == CHECKER_VERSION == "0.3.0"
    assert health["supergauge_checker_commit"] == CHECKER_SOURCE_COMMIT
    result = process({"operation": "audit-record", "record": _record()})
    assert result["checkerVersion"] == CHECKER_VERSION
    assert result["checkerCommit"] == CHECKER_SOURCE_COMMIT
