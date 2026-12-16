"""Vendored SuperGauge Open Factory Spec adapter, pinned to an unmerged PR.

Source: https://github.com/SuperagenticAI/supergauge, pull request #11
(branch ofs-adapter), head commit
66cdab276b9b6f7c062c13aee5f242ca06363620. PR #11 is stacked on unmerged
PRs #8 to #10. Re-pin to the checker-v0.4.0 tag once SuperGauge merges.

License: Apache-2.0, see LICENSE-APACHE-2.0.txt.

Vendored files and local changes:

- schema/x-supergauge.schema.json: unchanged.
- x_supergauge.py: path constants point at the copies beside this file.
- ofs_to_aqr.py: imports the vendored _jcs instead of SuperGauge's conformance/check.py.
- _jcs.py: the RFC 8785 canonicalizer copied from conformance/check.py.
- hooks/supergauge/hooks.json and merge_guard.py: unchanged.
- profiles/floors/*.yaml and measures/*.md: unchanged, used by the validator's
  profile and measure checks.

handler adapts the validator to SuperQode's extension registry.
"""

from __future__ import annotations

SUPERGAUGE_PR = 11
SUPERGAUGE_COMMIT = "66cdab276b9b6f7c062c13aee5f242ca06363620"
PINNED_CHECKER_TAG = "checker-v0.4.0"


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
