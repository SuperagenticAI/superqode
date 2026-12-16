"""Native desktop entry points for the existing SuperGauge A2A client."""

from __future__ import annotations

import asyncio
import ipaddress
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

import yaml

from superqode.a2a.client import A2AClient
from superqode.a2a.supergauge import URI
from superqode.a2a.types import TaskStatusValue

MAX_DOCUMENT_BYTES = 262_144
EXAMPLE = Path(__file__).with_name("supergauge_a2a_example.json")


class RecordLoader(yaml.SafeLoader):
    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise ValueError("YAML aliases are not supported; import a self-contained record")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        keys = [self.construct_object(key, deep=deep) for key, _ in node.value]
        if any(not isinstance(key, str) for key in keys) or len(set(keys)) != len(keys):
            raise ValueError("Document keys must be unique strings")
        return super().construct_mapping(node, deep=deep)


def document(text, name):
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"Choose a {name} first")
    if len(text.encode("utf-8")) > MAX_DOCUMENT_BYTES:
        raise ValueError(f"The {name} exceeds the 256 KB desktop import limit")
    value = yaml.load(text, Loader=RecordLoader)
    if not isinstance(value, dict):
        raise ValueError(f"The {name} must be a JSON or YAML object")
    # Also reject YAML-only types, NaN, and documents whose JSON expands past the limit.
    size = 0
    for chunk in json.JSONEncoder(allow_nan=False).iterencode(value):
        size += len(chunk.encode("utf-8"))
        if size > MAX_DOCUMENT_BYTES:
            raise ValueError(f"The {name} JSON exceeds the 256 KB desktop import limit")
    return value


def endpoint(value):
    if not isinstance(value, str) or len(value) > 2048:
        raise ValueError("Enter an A2A endpoint URL")
    value = value.strip().rstrip("/")
    parsed = urlsplit(value)
    host = parsed.hostname or ""
    try:
        local = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = host == "localhost"
    if not host or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Use an endpoint URL without credentials, query, or fragment")
    if parsed.scheme != "https" and not (parsed.scheme == "http" and local):
        raise ValueError("Use HTTPS for remote agents, or HTTP for a loopback agent")
    _ = parsed.port  # Validate the port before starting network activity.
    return value, local


def inspect(params):
    record = document(params.get("recordText"), "quality record")
    manifest_text = params.get("manifestText", "")
    manifest = document(manifest_text, "evidence manifest") if manifest_text else None
    subject = record.get("subject")
    candidate = subject.get("candidate") if isinstance(subject, dict) else None
    candidate = candidate if isinstance(candidate, dict) else {}
    verification = record.get("verification")
    verification = verification if isinstance(verification, dict) else {}
    return (
        record,
        manifest,
        {
            "recordID": str(record.get("record_id") or "Unspecified record"),
            "candidateDigest": str(candidate.get("digest") or ""),
            "configDigest": str(verification.get("config_digest") or ""),
        },
    )


async def call(method, params):
    url, local = endpoint(params.get("endpoint"))
    if method != "discover" and not local and params.get("allowRemote") is not True:
        raise ValueError("Confirm sending this record and manifest to the remote agent")
    # Reuse the client that negotiates the binding and checks activation and origin.
    async with A2AClient(
        url, strict_origin=True, timeout=25, max_response_bytes=2_000_000
    ) as client:
        if method == "discover":
            _, binding, version = await client._ensure_interface()
            card = client._card_data or {}
            extensions = (card.get("capabilities") or {}).get("extensions", [])
            extension = next((item for item in extensions if item.get("uri") == URI), None)
            operations = ((extension or {}).get("params") or {}).get("operations", [])
            return {
                "name": card.get("name", "A2A agent"),
                "endpoint": url,
                "supported": extension is not None and version == "1.0",
                "operations": operations,
                "binding": binding,
                "protocolVersion": version,
                "extensionURI": URI,
            }
        record, manifest, _ = inspect(params)
        expected = {}
        for field, argument in (
            ("candidateDigest", "expected_candidate_digest"),
            ("configDigest", "expected_config_digest"),
        ):
            value = params.get(field, "")
            if not isinstance(value, str):
                raise ValueError(f"{field} must be a SHA-256 digest")
            value = value.strip()
            if value:
                if not re.fullmatch(r"sha256:[0-9a-f]{64}", value):
                    raise ValueError(
                        f"{field} must be sha256: followed by 64 lowercase hex characters"
                    )
                expected[argument] = value
        task = await client.send_supergauge_record(
            record, operation=method, manifest=manifest, **expected
        )
        if getattr(getattr(task, "status", None), "state", None) != TaskStatusValue.COMPLETED:
            raise ValueError("The peer did not complete the record audit")
        artifacts = getattr(task, "artifacts", []) or []
        result = next(
            (
                part.data
                for artifact in artifacts
                if URI in (artifact.extensions or [])
                for part in artifact.parts
                if isinstance(part.data, dict) and part.data.get("operation") == method
            ),
            None,
        )
        if not isinstance(result, dict) or not isinstance(result.get("checks"), dict):
            raise ValueError("The peer did not return a SuperGauge result artifact")
        if any(
            not isinstance(result.get(key), list)
            for key in ("schemaErrors", "profileFailures", "bindingFailures")
        ):
            raise ValueError("The peer returned incomplete audit findings")
        if any(
            result["checks"].get(key) not in {"pass", "fail", "notChecked"}
            for key in ("schema", "profile", "manifestDigest", "signature", "evidenceReplay")
        ):
            raise ValueError("The peer returned incomplete audit checks")
        if result.get("authorizationGranted") is not False:
            raise ValueError("The peer returned an invalid release authorization claim")
        if any(result["checks"][key] != "notChecked" for key in ("signature", "evidenceReplay")):
            raise ValueError("The peer claimed checks outside this extension's scope")
        output = {"result": result, "endpoint": url}
        from superqode.gauge.agent_card import agent_card_measure

        freshness = agent_card_measure(record, client._card_body, client._card_url)
        if freshness is not None:
            # Observed from the card this call fetched; the record is not rewritten.
            output["measures"] = [freshness]
        if method == "exchange-record":
            preserved = result.get("recordJson") == json.dumps(record, allow_nan=False)
            manifest_preserved = manifest is None or result.get("manifestJson") == json.dumps(
                manifest, allow_nan=False
            )
            if not preserved or not manifest_preserved:
                raise ValueError(
                    "The peer changed the submitted record or manifest during exchange"
                )
            output["recordPreserved"] = True
        return output


def handle(method, params):
    action = method.removeprefix("a2a.supergauge.")
    if action == "example":
        example = json.loads(EXAMPLE.read_text())
        return {
            "recordText": json.dumps(example["record"], indent=2),
            "manifestText": json.dumps(example["manifest"], indent=2),
        }
    if action == "inspect":
        return inspect(params)[2]
    if action not in {"discover", "audit-record", "exchange-record"}:
        raise ValueError(f"Unknown SuperGauge A2A operation: {action}")
    return asyncio.run(call(action, params))
