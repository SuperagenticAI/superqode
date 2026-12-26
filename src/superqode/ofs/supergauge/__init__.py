"""Vendored SuperGauge Open Factory Spec adapter, pinned to checker-v0.5.0.

Source: https://github.com/SuperagenticAI/supergauge, tag checker-v0.5.0 at
commit f10b8889ed5e2a5b7c647fadf09a2da646ea13fd. The adapter first landed in
SuperGauge pull request #11, vendored earlier at its head
66cdab276b9b6f7c062c13aee5f242ca06363620.

Pinned checker hashes at the tag:
- conformance/check.py sha256
  68bc891ba8d79164f415841f3ae2f46ad0b74c7dc369e02b196a94ad2ef7e07f
- conformance/checker-files.sha256 sha256
  03b8f4c9c3e32a7c7f2e22397bdc3a394bae1964727dd2fcf40a8dc5d86bb209

The OFS examples pin release commit ed18c2571fbbed69d27d911420ff29318ffaa847,
an ancestor of the tag, whose checker files are identical. Per SuperGauge
conformance/PINNING.md section 6, a pin matches by sha256 rather than by
requiring the commit to equal the tag commit.

License: Apache-2.0, see LICENSE-APACHE-2.0.txt.

Vendored files and local changes:

- schema/x-supergauge.schema.json: unchanged.
- x_supergauge.py: path constants point at the copies beside this file.
- ofs_to_aqr.py: imports the vendored _jcs instead of SuperGauge's conformance/check.py.
- _jcs.py: the RFC 8785 canonicalizer copied from conformance/check.py.
- hooks/supergauge/hooks.json and merge_guard.py: unchanged.
- profiles/floors/*.yaml and measures/*.md: unchanged, used by the validator's
  profile and measure checks.
- checker-files.sha256: unchanged copy of conformance/checker-files.sha256.

handler adapts the validator to SuperQode's extension registry.
"""

from __future__ import annotations

SUPERGAUGE_PR = 11
SUPERGAUGE_COMMIT = "f10b8889ed5e2a5b7c647fadf09a2da646ea13fd"
SUPERGAUGE_TAG = "checker-v0.5.0"
CHECKER_SHA256 = "68bc891ba8d79164f415841f3ae2f46ad0b74c7dc369e02b196a94ad2ef7e07f"
CHECKER_FILES_SHA256 = "03b8f4c9c3e32a7c7f2e22397bdc3a394bae1964727dd2fcf40a8dc5d86bb209"
# Release commit that set checker 0.5.0; ancestor of the tag with identical checker files.
CHECKER_RELEASE_COMMIT = "ed18c2571fbbed69d27d911420ff29318ffaa847"
ACCEPTED_CHECKER_COMMITS = frozenset({SUPERGAUGE_COMMIT, CHECKER_RELEASE_COMMIT})


def docs_from_tree(tree) -> dict:
    """Map relative resource paths to parsed documents, as the validator expects."""
    docs = {}
    for group in tree.resources.values():
        for resource in group.values():
            docs[resource.path] = resource.data
    return docs


def handler(tree, sites) -> list:
    """Built-in x-supergauge handler for extensions.REGISTRY.

    Returns SuperQode diagnostics. SuperGauge warnings become warnings, every
    other severity becomes an error.
    """
    from ..validation import Diagnostic
    from .x_supergauge import diagnostics_for_sites

    produced = diagnostics_for_sites(list(sites), docs_from_tree(tree))
    return [
        Diagnostic(
            item.get("path", "factory.yaml"),
            item.get("code", "sg.unknown"),
            item.get("message", ""),
            item.get("pointer", ""),
            "warning" if item.get("severity") == "warning" else "error",
        )
        for item in produced
    ]


def register_builtin(registry=None) -> None:
    """Register the built-in handler unless a caller registered its own."""
    from .. import extensions

    registry = extensions.REGISTRY if registry is None else registry
    if registry is extensions.REGISTRY and not extensions.BUILTIN_SUPERGAUGE:
        return
    if registry.handler(extensions.SUPERGAUGE_EXTENSION) is None:
        registry.register(extensions.SUPERGAUGE_EXTENSION, handler)
