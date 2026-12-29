"""Three-way sync for one persistent guest directory and a changing Mac checkout."""

from __future__ import annotations

import base64
import io
import json
import shutil
import tarfile
from contextlib import contextmanager

from .thread_spaces import common_stamp, digest


def stamp(content, executable):
    return {"sha256": digest(content), "executable": bool(executable)}


def manifest(bundle):
    with tarfile.open(fileobj=io.BytesIO(bundle), mode="r:gz") as archive:
        return {
            item.name: stamp(archive.extractfile(item).read(), item.mode & 0o111)
            for item in archive
        }


def pull(backend, link):
    link.verify(backend)
    patch = backend.pull_diff(link.machine, link.space, digest(link.original)).get("diff")
    if not isinstance(patch, str) or len(patch.encode()) > 16 * 1024 * 1024:
        raise ValueError("Cannot review the cumulative workspace diff. Inspect the VM.")
    return patch


@contextmanager
def guest_tree(directory, link, patch):
    """Always validate the cumulative patch against the exact bytes initially imported."""
    from .superagentos_worker import _candidate
    from superqode.quorum.workflow import _worktree_change_operations

    files = manifest(link.original)
    with _candidate(directory, link.original, patch) as (tree, base, _, _):
        for operation, name in _worktree_change_operations(tree, base):
            if operation == "D":
                files.pop(name, None)
            else:
                path = tree / name
                files[name] = stamp(path.read_bytes(), path.stat().st_mode & 0o111)
        yield tree, files


# One isolated process in the existing Agent Space. Inputs travel over stdin, never
# through a shell. Validate the entire batch before changing the first file. Keep a
# displaced file if a concurrent save prevents exclusive restoration.
_SYNC = r"""
import base64, hashlib, json, os, stat, sys, tempfile
from pathlib import Path

def read(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError("Not a regular file")
        if b"\x00" in f.read(8192):
            raise ValueError("Binary VM files need manual sync")
        f.seek(0)
        return dict(sha256=hashlib.file_digest(f, "sha256").hexdigest(), executable=bool(st.st_mode & 0o111))

def check(path, old):
    if path.resolve() != path or path.is_symlink() or read(path) != old:
        raise ValueError("VM file changed during sync: " + str(path))

payload = json.load(sys.stdin)
root = Path.cwd()
if root != Path("/work") / payload["space"]:
    raise ValueError("Unexpected Agent Space")
entries = payload["files"]
for name, old, new, data in entries:
    path = root / name
    if not path.is_relative_to(root) or ".." in path.parts or ".git" in path.parts:
        raise ValueError("Unexpected path")
    check(path, old)
for name, old, new, data in entries:
    path = root / name
    path.parent.mkdir(exist_ok=True, parents=True)
    check(path, old)
    tmp = Path(tempfile.mkdtemp(dir=path.parent, prefix=".sq-sync-"))
    backup, staged = tmp / "original", tmp / "next"
    try:
        if new is not None:
            staged.write_bytes(base64.b64decode(data, validate=True))
            staged.chmod(0o755 if new["executable"] else 0o644)
            check(staged, new)
        if old is not None:
            os.rename(path, backup)
            check(backup, old)
        if new is not None:
            os.link(staged, path)
        if old is not None:
            check(backup, old)
            backup.unlink()
    except Exception:
        if backup.exists() or backup.is_symlink():
            try:
                os.link(backup, path, follow_symlinks=False)
                backup.unlink()
            except OSError:
                print("Original retained at " + str(backup), file=sys.stderr)
        raise
    finally:
        staged.unlink(missing_ok=True)
        if not any(tmp.iterdir()):
            tmp.rmdir()
"""


def sync_mac(backend, link, directory, bundle, current):
    """Only copy Mac-only edits. Repeating a partially completed batch is safe."""
    changed = {
        name
        for name in current.keys() | link.common.keys()
        if current.get(name) != link.common.get(name)
    }
    if not changed:
        return
    patch = pull(backend, link)
    with guest_tree(directory, link, patch) as (_, guest):
        todo = {name for name in changed if guest.get(name) != current.get(name)}
        conflicts = sorted(name for name in todo if guest.get(name) != link.common.get(name))
        if conflicts:
            raise ValueError(
                "Both Mac and VM changed "
                + ", ".join(conflicts[:5])
                + f". Reconcile in /work/{link.space} before retrying. No files synced."
            )
    if todo:
        with tarfile.open(fileobj=io.BytesIO(bundle), mode="r:gz") as archive:
            files = []
            for name in sorted(todo):
                raw = archive.extractfile(name).read() if name in current else b""
                if b"\0" in raw:
                    raise ValueError(
                        f"Cannot incrementally sync binary file {name}. Start a new thread."
                    )
                files.append(
                    [name, link.common.get(name), current.get(name), base64.b64encode(raw).decode()]
                )
        data = json.dumps({"space": link.space, "files": files}).encode()
        if len(data) > 12 * 1024 * 1024:
            raise ValueError("Mac edits exceed the incremental sync limit. Start a new thread.")
        link.verify(backend)
        result = backend.exec(
            link.machine,
            ["python3", "-I", "-c", _SYNC],
            space=link.space,
            stdin=data,
            timeout_sec=60,
        )
        if result["exit_code"] or result.get("timed_out"):
            raise ValueError(
                "VM sync interrupted. Check the workspace and retry. "
                + str(result.get("stderr", ""))[:500]
            )
        patch = pull(backend, link)
        with guest_tree(directory, link, patch) as (_, updated):
            if any(updated.get(n) != current.get(n) for n in changed):
                raise ValueError("VM changed during sync. Review the workspace before retrying.")
    link.update(common=json.dumps(current))
    link.common = current


def stage_delta(directory, link, bundle, patch):
    """The reviewed patch includes outstanding edits only, even after multiple Applies."""
    from .superagentos_worker import _candidate, _record_patch

    if not patch and (link.fresh or manifest(link.original) == link.common):
        return {}
    with guest_tree(directory, link, patch) as (guest_tree_path, guest):
        changed = {
            name
            for name in guest.keys() | link.common.keys()
            if guest.get(name) != link.common.get(name)
        }
        if not changed:
            return {}
        with _candidate(directory, bundle, "") as (tree, base, git, executable):
            for name in sorted(changed):
                dest = tree / name
                if name in guest:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(guest_tree_path / name, dest)
                    dest.chmod(0o755 if guest[name]["executable"] else 0o644)
                else:
                    dest.unlink()
            result = _record_patch(directory, tree, base, git, executable)
            if set(result["files_changed"]) != changed:
                raise ValueError("Guest changes include unsupported paths. Review in the VM.")
            return result


def record_apply(service, row, job_dir):
    """Advance only the paths actually written, never a later snapshot of the checkout."""
    saved = service._all("SELECT common FROM thread_spaces WHERE space=?", (row["space"],))[0]
    common = json.loads(saved["common"])
    for name, target in json.loads((job_dir / "guest-manifest.json").read_bytes())[
        "targets"
    ].items():
        if target is None:
            common.pop(name, None)
        else:
            common[name] = common_stamp(target)
    service._write(
        "UPDATE thread_spaces SET common=?,dirty=0 WHERE space=? AND head=?",
        (json.dumps(common), row["space"], row["head"]),
    )
