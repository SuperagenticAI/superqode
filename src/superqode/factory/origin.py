"""Where a Factory run came from. The goal stays the goal.

A person starting work names one of five kinds. Signed intake fills the same
record for the webhooks that already exist. The spec stage receives one line.
"""

from __future__ import annotations

from dataclasses import replace

KINDS = ("idea", "conversation", "tracker", "failure", "customer")
_LOCATOR_LIMIT = 500
_NOTE_LIMIT = 2000


def normalize(kind, locator="", note="") -> dict:
    """Return a bounded origin record, or reject a kind or field the contract does not allow."""
    if kind not in KINDS:
        raise ValueError(
            "Origin kind must be idea, conversation, tracker, failure, or customer"
        )
    return {
        "kind": kind,
        "locator": _text(locator, "locator", _LOCATOR_LIMIT, single_line=True),
        "note": _text(note, "note", _NOTE_LIMIT, single_line=False),
    }


def attach(plan, origin: dict):
    """Put a normalized origin on the compiled WorkOrder without changing its goal."""
    order = plan.work_order
    return replace(
        plan,
        work_order=replace(order, metadata={**order.metadata, "origin": dict(origin)}),
    )


def prompt_line(order) -> str:
    """One line for the spec stage. Empty when this run has no origin."""
    origin = _stored(order)
    if origin is None:
        return ""
    if origin["locator"]:
        return f"Origin: {origin['kind']} — {origin['locator']}"
    return f"Origin: {origin['kind']}"


def card(order) -> dict[str, str]:
    """Inbox fields. A malformed record stays off the card."""
    origin = _stored(order)
    if origin is None:
        return {}
    fields = {"origin_kind": origin["kind"], "origin_locator": origin["locator"]}
    if origin["note"]:
        fields["origin_note"] = origin["note"]
    return fields


def event_origin(kind: str, data: dict) -> dict:
    """Origin for an intake event. A schedule is a person's saved idea."""
    if not isinstance(data, dict):
        raise ValueError("Origin event must be an object")
    if kind == "github":
        issue = data.get("issue") if isinstance(data.get("issue"), dict) else {}
        repo = data.get("repository") if isinstance(data.get("repository"), dict) else {}
        number = issue.get("number")
        full_name = repo.get("full_name")
        fallback = ""
        if isinstance(full_name, str) and isinstance(number, int) and number >= 0:
            fallback = f"{full_name}#{number}"
        return normalize("tracker", _first_text(issue.get("html_url"), fallback))
    if kind == "linear":
        issue = data.get("data") if isinstance(data.get("data"), dict) else {}
        return normalize("tracker", _first_text(issue.get("url"), issue.get("identifier")))
    if kind == "monitor":
        return normalize("failure", _first_text(data.get("url"), data.get("event_id"), data.get("service")))
    if kind == "schedule":
        return normalize("idea")
    raise ValueError("Unknown origin event")


def _stored(order):
    raw = order.metadata.get("origin")
    if not isinstance(raw, dict):
        return None
    try:
        return normalize(raw.get("kind"), raw.get("locator") or "", raw.get("note") or "")
    except ValueError:
        return None


def _first_text(*values) -> str:
    for value in values:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _text(value, name, limit, *, single_line: bool) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError(f"Origin {name} must be text")
    if "\x00" in value or len(value.encode()) > limit:
        raise ValueError(f"Origin {name} exceeds its bound")
    value = value.strip()
    if single_line and any(character in value for character in "\r\n"):
        raise ValueError(f"Origin {name} must be a single line")
    return value
