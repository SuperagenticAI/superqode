"""Explicit native harness calls in isolated child processes and candidate roots."""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile


def environment():
    # Existing provider credentials remain in the explicit worker environment.
    # Do not propagate engine behavior toggles, Python injection or shell startup hooks.
    kept = {
        key: value
        for key, value in os.environ.items()
        if key
        in {
            "PATH",
            "HOME",
            "TMPDIR",
            "LANG",
            "LC_ALL",
            "SSL_CERT_FILE",
            "REQUESTS_CA_BUNDLE",
            "SYSTEMROOT",
        }
        or key.endswith(
            (
                "_API_KEY",
                "_API_BASE",
                "_BASE_URL",
                "_ACCESS_KEY_ID",
                "_SECRET_ACCESS_KEY",
                "_SESSION_TOKEN",
            )
        )
    }
    kept["PYTHONDONTWRITEBYTECODE"] = "1"
    kept["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])
    return kept


class NativeAdapter:
    def __call__(self, request):
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as errors:
            process = subprocess.Popen(
                [sys.executable, "-P", "-m", "superqode.ofs.worker"],
                stdin=subprocess.PIPE,
                stdout=output,
                stderr=errors,
                cwd=request["workspace"],
                env=environment(),
                start_new_session=True,
            )
            try:
                process.communicate(json.dumps(request).encode(), timeout=request["timeout"])
            except BaseException:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
                raise
            if process.returncode:
                raise RuntimeError(
                    "Native OFS worker did not complete; effect retained as uncertain"
                )
            if output.tell() > 1_000_000:
                raise RuntimeError("Native OFS worker output exceeds the result limit")
            output.seek(0)
            result = json.load(output)
            if not isinstance(result, dict) or not isinstance(result.get("content"), str):
                raise RuntimeError("Native OFS worker returned an invalid result")
            return result


def git(root, *args):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    result = subprocess.run(
        [
            "git",
            "-c",
            "core.hooksPath=" + os.devnull,
            "-c",
            "core.fsmonitor=false",
            "-c",
            "commit.gpgsign=false",
            "-C",
            str(root),
            *args,
        ],
        env=env,
        capture_output=True,
        timeout=120,
    )
    if result.returncode:
        raise ValueError("OFS candidate Git operation failed")
    return result.stdout


def checkout(repository, destination, revision=None):
    source = Path(repository).resolve()
    if revision is None:
        revision = git(source, "rev-parse", "HEAD").decode().strip()
    else:
        import re

        if not re.fullmatch(r"[a-fA-F0-9]{40}", revision):
            raise ValueError("Benchmark source revision must be a full Git commit SHA")
        if git(source, "cat-file", "-t", revision).strip() != b"commit":
            raise ValueError("Benchmark revision must identify a local commit")
    if git(source, "status", "--porcelain", "--untracked-files=all").strip():
        raise ValueError("OFS repository execution requires a clean committed source")
    # An independent clone, never a shared worktree or shared object store.
    git(source, "clone", "--no-hardlinks", "--no-checkout", "--", str(source), str(destination))
    git(destination, "checkout", "--detach", revision)
    return revision


def candidate(workspace, revision):
    if revision is None:
        return None
    git(workspace, "add", "--intent-to-add", "--all")
    patch = git(workspace, "diff", "--binary", "--no-ext-diff", "--no-textconv", revision)
    if len(patch) > 8_000_000:
        raise ValueError("Candidate patch exceeds the artifact size limit")
    return patch
