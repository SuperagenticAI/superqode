"""The pinned SuperGauge conformance checker, loaded byte for byte.

`conformance/check.py` is vendored unchanged from the SuperGauge tag recorded in
`schema/supergauge-contract.json`, and the contract test hashes it. SuperQode
decides conformance with that file, so a record SuperQode emits is judged by the
exact rules a third party runs. Nothing here reimplements a level check.

The checker imports its app-verification rules as a top-level module named
`app_verification`. Those rules are vendored unchanged as
`superqode.gauge.app_verification`, so the loader lends that module under the
expected name only while the checker module executes, then restores whatever was
there before.
"""

from __future__ import annotations

from functools import lru_cache
import importlib.util
from pathlib import Path
import sys
import threading
from types import ModuleType

CHECKER_DIR = Path(__file__).resolve().parent / "conformance"
CHECKER_PATH = CHECKER_DIR / "check.py"
CHECKER_VERSION_PATH = CHECKER_DIR / "checker-version.json"
_MODULE_NAME = "superqode.gauge._pinned_supergauge_check"
_LOAD_LOCK = threading.Lock()
_MISSING = object()


@lru_cache(maxsize=1)
def checker() -> ModuleType:
    """The vendored `check.py` module, loaded once."""
    from . import app_verification

    spec = importlib.util.spec_from_file_location(_MODULE_NAME, CHECKER_PATH)
    if spec is None or spec.loader is None:  # pragma: no cover - packaging fault
        raise ImportError(f"pinned SuperGauge checker is missing at {CHECKER_PATH}")
    module = importlib.util.module_from_spec(spec)
    with _LOAD_LOCK:
        previous = sys.modules.get("app_verification", _MISSING)
        sys.modules["app_verification"] = app_verification
        try:
            spec.loader.exec_module(module)
        finally:
            if previous is _MISSING:
                sys.modules.pop("app_verification", None)
            else:
                sys.modules["app_verification"] = previous
    return module


def jsonschema_available() -> bool:
    """Whether Draft 2020-12 schema validation can run for L1."""
    try:
        import jsonschema  # noqa: F401
    except ImportError:
        return False
    return True
