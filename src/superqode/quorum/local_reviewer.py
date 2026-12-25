"""Opt-in Ollama review seat. Only the review prompt reaches the loopback service."""

import http.client
import json
import os
import re
import time

from .ballot import parse_ballot_from_text


def _path():
    from .engine import default_quorum_state_root

    return default_quorum_state_root() / "ollama-reviewer.json"


def qualified():
    try:
        record = json.loads(_path().read_text())
        if (
            0 <= time.time() - record["checked"] < 86400
            and record.get("port", 11434) == int(os.environ.get("SUPERQODE_OLLAMA_PORT", "11434"))
            and record["model"]
            and record["id"] == "local-" + record["digest"][:16]
        ):
            return record
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def _api(method, body=None, timeout=5):
    connection = http.client.HTTPConnection(
        "127.0.0.1", int(os.environ.get("SUPERQODE_OLLAMA_PORT", "11434")), timeout=timeout
    )
    try:
        connection.request(
            "POST" if body else "GET",
            "/api/" + method,
            json.dumps(body) if body else None,
            {"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Check the running Ollama server and installed model.")
        data = json.loads(response.read(4_000_000))
        if not isinstance(data, dict) or data.get("error"):
            raise ValueError("Unexpected Ollama response.")
        return data
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError("Start Ollama on this machine at 127.0.0.1:11434 and retry.") from exc
    finally:
        connection.close()


def _installed(model):
    rows = _api("tags").get("models", [])
    row = next((r for r in rows if r.get("name") == model), None)
    if not row or not re.fullmatch("[0-9a-f]{64}", row.get("digest", "")):
        raise ValueError("Select an installed Ollama model by its exact name and tag.")
    show = _api("show", {"model": model})
    if (
        any(r.get("remote_model") or r.get("remote_host") for r in (show, row))
        or "cloud" in model.lower()
        or "completion" not in show.get("capabilities", [])
    ):
        raise ValueError("Choose local weights with completion support.")
    return row["digest"]


def _ask(model, prompt, timeout):
    answer = _api(
        "generate",
        {
            "model": model,
            "prompt": prompt,
            "format": "json",
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "num_ctx": 16384, "num_predict": 2048},
        },
        timeout=timeout,
    )
    if not answer.get("done") or answer.get("done_reason") == "length":
        raise ValueError("Incomplete review. Use a model with more context.")
    return str(answer.get("response", ""))


def qualify(model):
    started = time.monotonic()
    previous = qualified()
    if previous and previous["model"] == model:
        # A failed re-test must not leave this seat marked ready.
        _path().unlink(missing_ok=True)
    digest = _installed(model)
    member = "local-" + digest[:16]
    prompt = (
        "Review this Python function. It must add two integers. app.py:1 def add(a,b): return a-b\n"
        'Return only JSON {"verdict":"APPROVE or REQUEST_CHANGES","blocking_issues":'
        '[{"severity":"high","location":"app.py:1","rationale":"specific error"}],"summary":"review"}.'
        "Use an empty issues list only if correct."
    )
    ballot = parse_ballot_from_text(member, "build", 1, _ask(model, prompt, 90))
    if (
        not ballot.is_valid
        or ballot.verdict != "REQUEST_CHANGES"
        or not any(
            issue.is_blocking() and "app.py" in issue.location and issue.rationale.strip()
            for issue in ballot.blocking_issues
        )
    ):
        raise ValueError(
            "The model missed the known defect or returned an invalid review. Try another model."
        )
    if _installed(model) != digest:
        raise ValueError("Model changed during qualification.")
    record = dict(
        requested_context=16384,
        model=model,
        port=int(os.environ.get("SUPERQODE_OLLAMA_PORT", "11434")),
        family=_api("show", {"model": model})
        .get("model_info", {})
        .get("general.architecture", model.split(":")[0]),
        id=member,
        digest=digest,
        checked=time.time(),
        elapsed_ms=round(1000 * (time.monotonic() - started)),
    )
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record))
    return record


def check_model(member):
    """Verify the pinned local weights without a generation or a download."""
    record = qualified()
    if (
        not record
        or record.get("port", 11434) != int(os.environ.get("SUPERQODE_OLLAMA_PORT", "11434"))
        or record["id"] != member
        or _installed(record["model"]) != record["digest"]
    ):
        raise ValueError("Local reviewer is missing, expired or changed. Qualify it again.")
    return record


def invoke(member, prompt, timeout):
    if member.startswith("local-write-"):
        from .local_writer import check

        record = check(member)
    else:
        record = check_model(member)
    result = _ask(record["model"], prompt, timeout)
    if _installed(record["model"]) != record["digest"]:
        raise ValueError("Local reviewer changed during review.")
    return result
