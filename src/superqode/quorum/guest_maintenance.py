"""Standalone guest helper, sent via stdin to the VM's isolated system Python.

Only the pinned single-binary Antigravity package can be restored. The Linux
guest owns the catalog, receipt and executable. No host files are installed.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile


def original(installer, spec):
    link = installer.entry("agy")
    root = installer.repository().resolve(strict=True)
    binary = link.resolve(strict=True)
    target = binary.parent.parent
    receipt = target / "installed.json"
    if (
        not link.is_symlink()
        or Path(os.readlink(link)) != binary
        or target.parent != root
        or not target.name.startswith("agy-")
        or binary != target / "bin/agy"
        or set(target.iterdir()) != {binary.parent, receipt}
    ):
        raise ValueError("Unrecognized managed layout")
    siblings = set(binary.parent.iterdir()) - {binary}
    if len(siblings) != 1:
        raise ValueError("No unique original")
    old = siblings.pop()
    if not re.fullmatch(r"agy[.][0-9]+[.]old", old.name):
        raise ValueError("Unrecognized backup")
    for path in (receipt, binary, old):
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise ValueError("Unexpected package file")
    proof = json.loads(receipt.read_bytes())
    if proof["lock"] != installer.fingerprint(spec):
        raise ValueError("Changed package lock")
    # Compute the original two-entry SuperagentOS tree_digest without writing
    # anything during preview. The real installer rechecks the staged tree.
    with old.open("rb") as stream:
        content = hashlib.file_digest(stream, "sha256").hexdigest()
    digest = hashlib.sha256()
    for name, path, value in (("bin/agy", old, content), ("bin", old.parent, None)):
        digest.update(json.dumps([name, path.stat().st_mode, value]).encode() + b"\n")
    if digest.hexdigest() != proof["tree_sha256"] or not os.access(old, os.X_OK):
        raise ValueError("Original failed verification")
    return link, binary, old, receipt, proof


def restore(installer, book):
    root = installer.repository().resolve(strict=True)
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        link, binary, old, receipt, proof = original(installer, book["agy"])
        # Stage a new package. Keep the previous directory (including the
        # newer binary) intact and switch the managed symlink atomically.
        target = Path(tempfile.mkdtemp(prefix="agy-", dir=root))
        staged = target / "bin/agy"
        try:
            staged.parent.mkdir()
            staged.parent.chmod(stat.S_IMODE(old.parent.stat().st_mode))
            shutil.copy2(old, staged)
            shutil.copy2(receipt, target / "installed.json")
            if installer.tree_digest(target) != proof["tree_sha256"]:
                raise ValueError("Staged package failed verification")
            installer.sync_payload(lock.fileno())
            with tempfile.TemporaryDirectory(dir=link.parent) as tmp:
                new, rollback = Path(tmp) / "new", Path(tmp) / "rollback"
                new.symlink_to(staged)
                rollback.symlink_to(binary)
                if os.readlink(link) != str(binary):
                    raise ValueError("Managed link changed")
                os.replace(new, link)
                try:
                    if not installer.plan("agy", book)["verified"]:
                        raise ValueError("Restored package failed verification")
                    installer.state.flush_directory(link.parent)
                except Exception:
                    if os.readlink(link) == str(staged):
                        os.replace(rollback, link)
                    raise
        finally:
            if link.resolve() != staged:
                shutil.rmtree(target, ignore_errors=True)
        return binary.parent.parent.name


def main():
    sys.path.insert(0, "/usr/local/lib/superagentos")
    import installers

    book = installers.catalog()
    action, *clients = sys.argv[1:]
    result = {"versions": {name: book[name]["version"] for name in clients}}
    if action == "inspect":
        original(installers, book["agy"])
        result["recoverable"] = True
    elif action == "restore":
        result["retained"] = restore(installers, book)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
