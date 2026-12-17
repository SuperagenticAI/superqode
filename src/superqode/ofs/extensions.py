"""Opaque OFS ``x-`` extension inventory and the SuperGauge extension point.

OFS keeps core objects strict and allows vendor fields prefixed with ``x-``.
This module lists where those fields appear without interpreting or emitting
their values. ``x-supergauge`` is reserved as the attachment point for a future
SuperGauge verify stage and merge hook. SuperGauge owns that format, so no
handler is registered here and no payload shape is assumed. A handler added
later receives the tree and the captured extension sites and returns diagnostics.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

SUPERGAUGE_EXTENSION = "x-supergauge"

# Document kinds whose resources are scanned for extension keys.
_KINDS = (
    "factory",
    "worker",
    "automation",
    "runner",
    "webhook",
    "scorer",
    "benchmark-suite",
    "benchmark-task",
)


@dataclass(frozen=True)
class ExtensionSite:
    path: str
    pointer: str
    key: str
    value: object


def _escape(part):
    return str(part).replace("~", "~0").replace("/", "~1")


def _walk(value, path, pointer, found):
    if isinstance(value, dict):
        for key, child in value.items():
            child_pointer = pointer + "/" + _escape(key)
            if isinstance(key, str) and key.startswith("x-"):
                found.append(ExtensionSite(path, child_pointer, key, child))
                # Nested keys inside an extension belong to that extension.
                continue
            _walk(child, path, child_pointer, found)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _walk(child, path, pointer + "/" + str(index), found)


def collect_extensions(tree) -> list[ExtensionSite]:
    """Return every ``x-`` key in schema-validated resources, in file order."""
    found: list[ExtensionSite] = []
    for kind in _KINDS:
        for resource in tree.group(kind).values():
            _walk(resource.data, resource.path, "", found)
    return found


ExtensionHandler = Callable[[object, list], list]


class ExtensionRegistry:
    """Maps an ``x-`` key to a handler. Unregistered keys stay opaque."""

    def __init__(self):
        self._handlers: dict[str, ExtensionHandler] = {}

    def register(self, key: str, handler: ExtensionHandler) -> None:
        if not isinstance(key, str) or not key.startswith("x-"):
            raise ValueError("Extension keys must start with x-")
        self._handlers[key] = handler

    def unregister(self, key: str) -> None:
        self._handlers.pop(key, None)

    def handler(self, key: str):
        return self._handlers.get(key)

    @property
    def registered(self):
        return tuple(sorted(self._handlers))


# Process-wide registry. SuperGauge can register a verify-stage or merge-hook
# handler for ``x-supergauge`` once its mapping and fixtures are published.
REGISTRY = ExtensionRegistry()

# Set false to leave x-supergauge opaque, without the built-in SuperGauge handler.
BUILTIN_SUPERGAUGE = True


def extension_report(tree, registry: ExtensionRegistry | None = None):
    """Summarise extensions without exposing payloads.

    Returns ``(summary, supergauge_sites, supergauge_handler)``.
    """
    registry = REGISTRY if registry is None else registry
    sites = collect_extensions(tree)
    by_key: dict[str, list[dict]] = {}
    for site in sites:
        by_key.setdefault(site.key, []).append({"path": site.path, "pointer": site.pointer})
    supergauge = [site for site in sites if site.key == SUPERGAUGE_EXTENSION]
    handler = registry.handler(SUPERGAUGE_EXTENSION)
    summary = {
        "extensions": {key: entries for key, entries in sorted(by_key.items())},
        "supergauge": {
            "extension": SUPERGAUGE_EXTENSION,
            "declared": bool(supergauge),
            "locations": [{"path": s.path, "pointer": s.pointer} for s in supergauge],
            "handler_registered": handler is not None,
            "status": (
                "not_declared"
                if not supergauge
                else "handled"
                if handler is not None
                else "declared_unhandled"
            ),
        },
    }
    return summary, supergauge, handler
