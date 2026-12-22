#!/bin/sh
set -eu
WHEEL=/opt/sq/superqode-2.50.1+workbench.1-py3-none-any.whl
VENV="${HOME}/.sq-venv"

find_uv() {
  if [ -x /opt/harbor-acp-tools/uv ]; then
    echo /opt/harbor-acp-tools/uv
    return
  fi
  if command -v uv >/dev/null 2>&1; then
    command -v uv
    return
  fi
  UV_HOME="${HOME}/.sq-uv"
  if [ ! -x "$UV_HOME/uv" ]; then
    mkdir -p "$UV_HOME"
    python3 - "$UV_HOME" <<'PY'
import os, platform, tarfile, urllib.request, sys
dest = sys.argv[1]
machine = platform.machine().lower()
arch = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"}[machine]
url = f"https://github.com/astral-sh/uv/releases/latest/download/uv-{arch}-unknown-linux-gnu.tar.gz"
path = os.path.join(dest, "uv.tgz")
urllib.request.urlretrieve(url, path)
with tarfile.open(path) as tar:
    tar.extractall(dest)
# tarball contains uv-<target>/uv
for root, _dirs, files in os.walk(dest):
    if "uv" in files and root != dest:
        src = os.path.join(root, "uv")
        os.replace(src, os.path.join(dest, "uv"))
        break
os.chmod(os.path.join(dest, "uv"), 0o755)
PY
  fi
  echo "$UV_HOME/uv"
}

if [ ! -x "$VENV/bin/superqode" ]; then
  UV=$(find_uv)
  "$UV" python install 3.12
  "$UV" venv --python 3.12 "$VENV"
  "$UV" pip install --python "$VENV/bin/python" "$WHEEL"
fi
exec "$VENV/bin/superqode" "$@"
