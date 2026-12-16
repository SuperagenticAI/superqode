"""`interop.agent_card_fresh`: is the record's A2A Agent Card the one served now.

Computed only from Agent Card bytes SuperQode actually fetched for this
emission; never from a declared digest, and never by fetching a URL taken from
a record. Follows the SuperGauge measure definition:

- absent `subject.agent_card`: the measure is not reported;
- true only when `well_known_url` and `card_digest` are set, the SHA-256 of the
  fetched bytes equals `card_digest`, the body is a JSON object, and every
  `skill_ids` entry is a skill id on that card;
- false otherwise.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

MEASURE_ID = "interop.agent_card_fresh"


def card_digest(body: bytes) -> str:
    return "sha256:" + hashlib.sha256(body).hexdigest()


def card_binding(
    well_known_url: str,
    body: bytes,
    *,
    skill_ids: list[str] | None = None,
    etag: str | None = None,
    version: str | None = None,
) -> dict[str, Any]:
    """A `subject.agent_card` block for card bytes fetched or published now."""
    binding: dict[str, Any] = {"well_known_url": well_known_url, "card_digest": card_digest(body)}
    if skill_ids:
        binding["skill_ids"] = sorted(set(skill_ids))
    if etag:
        binding["etag"] = etag
    if version:
        binding["version"] = version
    return binding


def _same_url(left: str, right: str) -> bool:
    return str(left).split("?", 1)[0].rstrip("/") == str(right).split("?", 1)[0].rstrip("/")


def agent_card_fresh(binding: dict[str, Any], body: bytes | None) -> bool:
    if not isinstance(binding, dict) or not binding.get("well_known_url"):
        return False
    if not binding.get("card_digest") or not body:
        return False
    if card_digest(body) != binding["card_digest"]:
        return False
    try:
        card = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return False
    if not isinstance(card, dict):
        return False
    wanted = binding.get("skill_ids") or []
    skills = {s.get("id") for s in card.get("skills") or [] if isinstance(s, dict)}
    return all(skill in skills for skill in wanted)


def agent_card_measure(
    record: dict[str, Any], body: bytes | None, fetched_url: str
) -> dict[str, Any] | None:
    """The measure for a record whose agent card SuperQode just fetched.

    Returns None when the record carries no `subject.agent_card`, or when the
    card fetched was not the one the record names (then nothing was observed).
    """
    subject = record.get("subject") if isinstance(record, dict) else None
    binding = subject.get("agent_card") if isinstance(subject, dict) else None
    if not isinstance(binding, dict):
        return None
    if not _same_url(binding.get("well_known_url", ""), fetched_url):
        return None
    return {"id": MEASURE_ID, "value": agent_card_fresh(binding, body)}
