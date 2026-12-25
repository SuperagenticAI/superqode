"""Independent A2A 1.0 HTTP+JSON wire check using only the Python standard library."""

import argparse
import json
import uuid
from urllib.parse import quote, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("token")
    parser.add_argument("message", nargs="?", default="Python A2A interoperability check")
    args = parser.parse_args()
    base = args.url.rstrip("/")
    opener = build_opener(NoRedirect)
    with opener.open(base + "/.well-known/agent-card.json", timeout=10) as response:
        card = json.load(response)
    endpoint = next(
        (
            item["url"].rstrip("/")
            for item in card["supportedInterfaces"]
            if item["protocolBinding"].upper() == "HTTP+JSON" and item["protocolVersion"] == "1.0"
        ),
        "",
    )
    if (
        not endpoint
        or urlsplit(endpoint)[:2] != urlsplit(base)[:2]
        or urlsplit(base).scheme not in {"http", "https"}
    ):
        parser.error("A same-origin A2A 1.0 HTTP+JSON interface is required")

    def request(path, payload=None):
        headers = {
            "Authorization": "Bearer " + args.token,
            "Content-Type": "application/json",
            "A2A-Version": "1.0",
        }
        data = json.dumps(payload).encode() if payload else None
        with opener.open(
            Request(endpoint + path, data=data, headers=headers), timeout=10
        ) as response:
            return json.load(response)

    sent = request(
        "/message:send",
        {
            "message": {
                "messageId": str(uuid.uuid4()),
                "role": "ROLE_USER",
                "parts": [{"text": args.message}],
            },
            "configuration": {"acceptedOutputModes": ["text/plain"]},
        },
    )
    task = sent.get("task", sent)
    fetched = request("/tasks/" + quote(task["id"], safe=""))
    text = next(
        (p.get("text", "") for a in task.get("artifacts", []) for p in a.get("parts", [])), ""
    )
    print(
        json.dumps(
            dict(
                agent=card["name"],
                interfaceUrl=endpoint,
                taskId=task["id"],
                state=task["status"]["state"],
                fetchedState=fetched["status"]["state"],
                artifactText=text,
            )
        )
    )


if __name__ == "__main__":
    main()
