"""Version and source identity of the bundled SuperGauge checker contract."""

import json
from pathlib import Path

_SCHEMA = Path(__file__).parent / "schema"
_VERSION = json.loads((_SCHEMA / "checker-version.json").read_text())
_CONTRACT = json.loads((_SCHEMA / "supergauge-contract.json").read_text())

CHECKER_VERSION = _VERSION["version"]
CHECKER_SPEC_ID = f"checker-v{CHECKER_VERSION}"
CHECKER_SOURCE_COMMIT = _CONTRACT["source_base_commit"]
