"""Run the pinned SuperGauge checker the way a third party does, through its CLI.

The checker is the vendored `conformance/check.py` from the tag in
`src/superqode/gauge/schema/supergauge-contract.json`. No network and no sibling
checkout is involved. Set SUPERGAUGE_CHECKER to a check.py path to also try a
local SuperGauge checkout by hand.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

_PINNED_CLI = (
    "import sys; from superqode.gauge.pinned import checker; "
    "sys.argv = ['check.py', *sys.argv[1:]]; raise SystemExit(checker().main())"
)


def run_checker(record: Path, *args: str) -> subprocess.CompletedProcess:
    override = os.environ.get("SUPERGAUGE_CHECKER")
    command = [sys.executable, override] if override else [sys.executable, "-c", _PINNED_CLI]
    return subprocess.run(
        [*command, str(record), *args], capture_output=True, text=True, check=False
    )
