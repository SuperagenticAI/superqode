"""Version and source identity of the bundled SuperGauge checker contract."""

import json
from pathlib import Path

_GAUGE = Path(__file__).parent
_VERSION = json.loads((_GAUGE / "conformance" / "checker-version.json").read_text())
_CONTRACT = json.loads((_GAUGE / "schema" / "supergauge-contract.json").read_text())

CHECKER_VERSION = _VERSION["version"]
CHECKER_SPEC_ID = f"checker-v{CHECKER_VERSION}"
CHECKER_SOURCE_COMMIT = _CONTRACT["source_base_commit"]
CHECKER_SOURCE_TAG = _CONTRACT.get("source_tag", CHECKER_SPEC_ID)
