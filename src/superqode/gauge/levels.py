"""Conformance level checks for an Agent Quality Record.

Every rule comes from the pinned SuperGauge checker (`conformance/check.py` at
the tag in `schema/supergauge-contract.json`), loaded unchanged by
:mod:`superqode.gauge.pinned`. This module only adapts it for callers inside
SuperQode:

- L1 fails closed when `jsonschema` is missing. The upstream checker falls back
  to a top-level key check in that case, which would let a malformed record
  reach L1. `jsonschema` is a core SuperQode dependency, so this only trips in a
  damaged install, and it then holds instead of passing.
- A malformed record can make a level check raise. That becomes a failure at
  the level that raised, never a pass and never an uncaught error.
"""

from __future__ import annotations

from typing import Any

from .pinned import checker, jsonschema_available

LEVELS = ("L1", "L2", "L3", "L4")

_check = checker()
DIGEST = _check.DIGEST
MODEL_GRADED = frozenset(_check.MODEL_GRADED)
SCHEMA_PATH = _check.SCHEMA_PATH
JSONSCHEMA_MISSING = (
    "jsonschema is not installed, so L1 schema validation cannot run; install superqode "
    "with its default dependencies"
)
_LEVEL_CHECKS = (
    ("L1", _check.check_l1),
    ("L2", _check.check_l2),
    ("L3", _check.check_l3),
    ("L4", _check.check_l4),
)


def _unreadable(error: Exception) -> str:
    return f"record could not be evaluated ({type(error).__name__})"


def check_levels(record: dict[str, Any]) -> dict[str, list[str]]:
    """Return the failures at each level. An empty list means the level is met."""
    if not isinstance(record, dict):
        return {level: ["record must be a mapping"] for level in LEVELS}
    result = _check.Result()
    if not jsonschema_available():
        result.fail("L1", JSONSCHEMA_MISSING)
    for level, run in _LEVEL_CHECKS:
        try:
            run(record, result)
        except Exception as error:  # malformed input must hold, not crash
            result.fail(level, _unreadable(error))
    return {level: list(result.failures[level]) for level in LEVELS}


def highest_level(record: dict[str, Any]) -> str | None:
    """The highest cumulative level met, or None."""
    failures = check_levels(record)
    reached: str | None = None
    for level in LEVELS:
        if failures[level]:
            break
        reached = level
    return reached


def _guarded(rule, record: dict[str, Any]) -> list[str]:
    if not isinstance(record, dict):
        return ["record must be a mapping"]
    try:
        return list(rule(record))
    except Exception as error:
        return [_unreadable(error)]


def integrity_failures(record: dict[str, Any]) -> list[str]:
    """RFC 0005 deterministic test-integrity ship blockers."""
    if not isinstance(record, dict):
        return []
    return _guarded(_check.integrity_failures, record)


def gate_floor_failures(record: dict[str, Any]) -> list[str]:
    """Compare recorded minimum floors with their matching measures."""
    if not isinstance(record, dict):
        return []
    return _guarded(_check.gate_floor_failures, record)


def release_failures(record: dict[str, Any]) -> list[str]:
    """Release approval checks the checker applies after conformance."""
    return _guarded(_check.release_failures, record)
