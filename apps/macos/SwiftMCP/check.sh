#!/bin/bash
# From the repository root. Keep stdout machine-readable.
set -euo pipefail
cd "$(dirname "$0")/../../.."
package=apps/macos/SwiftMCP
swift test --build-system native --package-path "$package" --disable-automatic-resolution >&2
swift build --build-system native --package-path "$package" --disable-automatic-resolution --product MCPInterop >&2
swift build --build-system native --package-path "$package" --disable-automatic-resolution --product SuperQodeMCP >&2
exec "${PYTHON:-.venv/bin/python}" "$package/check.py"
