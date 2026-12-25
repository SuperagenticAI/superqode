"""Independent SuperGauge A2A 1.0 exchange using the Python standard library."""

import argparse
import json
import uuid
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

URI = "https://superqode.dev/extensions/supergauge/v1"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("record", type=Path)
    parser.add_argument("manifest", nargs="?", type=Path)
    args = parser.parse_args()
    raw = args.record.read_bytes().decode()
    json.loads(raw)
    with urlopen(args.origin.rstrip("/") + "/.well-known/agent-card.json", timeout=10) as response:
        card = json.load(response)
    if not any(item["uri"] == URI for item in card["capabilities"]["extensions"]):
        parser.error("Profile not advertised")
    endpoint = next(
        (
            i["url"]
            for i in card["supportedInterfaces"]
            if i["protocolVersion"] == "1.0" and i["protocolBinding"] == "HTTP+JSON"
        ),
        "",
    )
    if not endpoint or urlsplit(endpoint)[:2] != urlsplit(args.origin)[:2]:
        parser.error("Missing same-origin A2A interface")
    payload = {"operation": "exchange-record", "recordJson": raw}
    if args.manifest:
        payload["manifestJson"] = args.manifest.read_bytes().decode()
    body = {
        "message": {
            "messageId": str(uuid.uuid4()),
            "role": "ROLE_USER",
            "extensions": [URI],
            "parts": [{"data": payload}],
        },
        "configuration": {"acceptedOutputModes": ["application/json"]},
    }
    headers = {"Content-Type": "application/a2a+json", "A2A-Version": "1.0", "A2A-Extensions": URI}
    req = Request(endpoint.rstrip("/") + "/message:send", json.dumps(body).encode(), headers)
    with urlopen(req, timeout=10) as response:
        if URI not in [v.strip() for v in response.headers.get("A2A-Extensions", "").split(",")]:
            parser.error("Activation not confirmed")
        wire = json.load(response)
    task = wire.get("task") or wire["result"]["task"]
    result = next(
        p["data"]
        for a in task["artifacts"]
        if URI in a.get("extensions", [])
        for p in a["parts"]
        if "data" in p
    )
    if result["recordJson"] != raw:
        parser.error("Serialized record changed")
    if result["authorizationGranted"] is not False or any(
        result["checks"][key] != "notChecked" for key in ("signature", "evidenceReplay")
    ):
        parser.error("Unverified evidence or authority")
    summary = {
        k: result.get(k)
        for k in ("highestLevelMet", "checks", "profileFailures", "bindingFailures")
    }
    print(json.dumps({**summary, "recordPreserved": True}))


if __name__ == "__main__":
    main()
