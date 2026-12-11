"""Desktop RPCs use real A2A discovery, activation, and artifacts over ASGI."""

import json

import httpx
import pytest

from superqode.a2a.client import A2AClient
from superqode.a2a.server import A2AServer, A2AServerConfig
from superqode.a2a.supergauge import process
from superqode.desktop_service import supergauge_a2a as desktop
from superqode.harness import DirectPythonHarnessAdapter, HarnessProtocolController
from superqode.harness.store import MemoryHarnessStore


@pytest.fixture
def peer(tmp_path, monkeypatch):
    async def no_execution(message, session):
        raise AssertionError("A record audit must not execute an agent")

    controller = HarnessProtocolController(
        [DirectPythonHarnessAdapter("test", no_execution)], store=MemoryHarnessStore()
    )
    server = A2AServer(
        controller,
        A2AServerConfig(
            url="http://127.0.0.1:8787",
            supergauge_extension_enabled=True,
            task_store_path=None,
            working_directory=tmp_path,
        ),
    )

    def client(url, **kwargs):
        http = httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app))
        return A2AClient(url, http_client=http, **kwargs)

    monkeypatch.setattr(desktop, "A2AClient", client)
    return server


def inputs():
    example = desktop.handle("a2a.supergauge.example", {})
    metadata = desktop.handle("a2a.supergauge.inspect", example)
    return {**example, **metadata, "endpoint": "http://127.0.0.1:8787"}


def test_bundled_example_is_valid_and_explicitly_synthetic():
    value = json.loads(desktop.EXAMPLE.read_text())
    result = process({"operation": "audit-record", **value})
    assert all(result["checks"][key] == "pass" for key in ("schema", "profile", "manifestDigest"))
    assert value["record"]["decision"]["verdict"] == "hold"
    assert "Synthetic" in value["manifest"]["description"]


def test_desktop_discovers_audits_exchanges_and_detects_mismatch(peer):
    params = inputs()
    discovery = desktop.handle("a2a.supergauge.discover", params)
    assert discovery["supported"] and discovery["protocolVersion"] == "1.0"
    audit = desktop.handle("a2a.supergauge.audit-record", params)["result"]
    assert audit["checks"]["manifestDigest"] == "pass"
    assert audit["authorizationGranted"] is False
    exchanged = desktop.handle("a2a.supergauge.exchange-record", params)
    assert exchanged["recordPreserved"]
    assert json.loads(exchanged["result"]["recordJson"]) == json.loads(params["recordText"])
    mismatch = desktop.handle(
        "a2a.supergauge.audit-record", {**params, "candidateDigest": "sha256:" + "0" * 64}
    )
    assert mismatch["result"]["bindingFailures"] == ["expectedCandidateDigest mismatch"]


def test_manifest_changes_are_reported_as_findings(peer):
    params = inputs()
    manifest = json.loads(params["manifestText"])
    manifest["description"] = "Changed"
    result = desktop.handle(
        "a2a.supergauge.audit-record", {**params, "manifestText": json.dumps(manifest)}
    )
    assert result["result"]["checks"]["manifestDigest"] == "fail"


@pytest.mark.parametrize("change", ["authorization", "signature", "record", "manifest"])
def test_desktop_rejects_changed_exchange_or_out_of_scope_claims(peer, monkeypatch, change):
    from superqode.a2a import supergauge

    original = supergauge.process

    def tampered(payload):
        result = original(payload)
        if change == "authorization":
            result["authorizationGranted"] = True
        elif change == "signature":
            result["checks"]["signature"] = "pass"
        elif change == "record":
            result["recordJson"] = "{}"
        else:
            result["manifestJson"] = "{}"
        return result

    monkeypatch.setattr(supergauge, "process", tampered)
    with pytest.raises(ValueError, match="authorization|outside|changed"):
        desktop.handle("a2a.supergauge.exchange-record", inputs())


def test_remote_submission_requires_explicit_consent_before_network(monkeypatch):
    monkeypatch.setattr(
        desktop, "A2AClient", lambda *a, **kw: pytest.fail("Unexpected network activity")
    )
    with pytest.raises(ValueError, match="Confirm sending"):
        desktop.handle(
            "a2a.supergauge.audit-record", {**inputs(), "endpoint": "https://a2a.superqode.dev"}
        )


@pytest.mark.parametrize(
    "url",
    [
        "http://remote.example",
        "file:///etc/passwd",
        "https://user:secret@example.com",
        "https://example.com/#fragment",
    ],
)
def test_endpoint_rejects_insecure_or_credential_urls(url):
    with pytest.raises(ValueError):
        desktop.endpoint(url)


@pytest.mark.parametrize(
    "text", ["[]", "x: &x [*x]", "x: 1\nx: 2", "x: .nan", "a" * (desktop.MAX_DOCUMENT_BYTES + 1)]
)
def test_import_rejects_ambiguous_or_oversized_documents(text):
    with pytest.raises((ValueError, TypeError)):
        desktop.document(text, "record")


def test_yaml_import_and_malformed_subject_are_handled_locally():
    result = desktop.handle(
        "a2a.supergauge.inspect", {"recordText": "subject: wrong-type\nverification: []"}
    )
    assert result["candidateDigest"] == ""
    assert result["configDigest"] == ""


def test_existing_agent_without_extension_is_not_supported(peer):
    del peer.agent_card.capabilities.extensions[:]
    value = desktop.handle("a2a.supergauge.discover", {"endpoint": "http://127.0.0.1:8787"})
    assert not value["supported"]


def test_desktop_service_routes_extension_calls(tmp_path):
    from superqode.desktop_service.service import DesktopService

    service = DesktopService(tmp_path)
    try:
        assert "recordText" in service.dispatch("a2a.supergauge.example", {})
    finally:
        service.close()
