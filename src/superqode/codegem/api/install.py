"""Latest-release discovery, verified atomic installation and per-job retention."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile

from .config import atomic_json, read_json, user_root

REPOSITORY = "https://api.github.com/repos/google-gemini/gemini-api-cli/releases/latest"
RELEASES = "https://github.com/google-gemini/gemini-api-cli/releases/download/"


@contextmanager
def install_lock(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / "install.lock").open("a+b") as f:
        if os.name == "nt":
            import msvcrt

            f.write(b"0")
            f.flush()
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f, fcntl.LOCK_UN)


def fetch(url, *, headers=None, limit=100_000_000):
    request = urllib.request.Request(
        url, headers={"User-Agent": "SuperQode-CodeGem", **(headers or {})}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        content = response.read(limit + 1)
        if len(content) > limit:
            raise ValueError("Release download exceeds the size limit")
        return content, dict(response.headers)


def platform_asset():
    system = platform.system()
    arch = {"AMD64": "x86_64", "amd64": "x86_64", "aarch64": "arm64"}.get(
        platform.machine(), platform.machine()
    )
    if system not in {"Linux", "Darwin", "Windows"} or arch not in {"x86_64", "arm64"}:
        raise ValueError("No Gemini API CLI release for this platform")
    return f"gemini-api_{system}_{arch}." + ("zip" if system == "Windows" else "tar.gz")


class Installer:
    def __init__(self, root=None):
        self.root = Path(root or user_root())

    def state(self, status, **values):
        atomic_json(self.root / "state.json", dict(status=status, **values))

    def latest(self):
        cached = read_json(self.root / "release.json")
        headers = {"If-None-Match": cached["etag"]} if cached.get("etag") else {}
        try:
            raw, received = fetch(REPOSITORY, headers=headers, limit=2_000_000)
            release = json.loads(raw)
        except urllib.error.HTTPError as exc:
            if exc.code != 304 or not cached.get("release"):
                raise
            return cached["release"]
        tag = release.get("tag_name", "")
        if (
            release.get("prerelease")
            or release.get("draft")
            or not re.fullmatch(r"v?\d+\.\d+\.\d+", tag)
        ):
            raise ValueError("Latest release is not a stable semantic version")
        atomic_json(
            self.root / "release.json", dict(release=release, etag=received.get("ETag", ""))
        )
        return release

    def validate(self, binary, version):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("GEMINI_", "GOOGLE_"))}
        cases = [
            ["version"],
            ["image", "icon", "--dry-run", "--agent-mode", "-o", "json"],
            [
                "agent",
                "run",
                "research",
                "--agent",
                "deep-research-preview-04-2026",
                "--background",
                "--dry-run",
                "-o",
                "json",
            ],
            ["generate", "hello", "--stream=false", "--dry-run", "-o", "json"],
        ]
        for args in cases:
            result = subprocess.run([str(binary), *args], env=env, capture_output=True, timeout=15)
            if result.returncode or len(result.stdout) > 2_000_000:
                raise ValueError("Latest Gemini API CLI failed offline compatibility checks")
            if args == ["version"]:
                if not re.search(
                    r"\b" + re.escape(version.lstrip("v")) + r"\b", result.stdout.decode()
                ):
                    raise ValueError("CLI binary version does not match release")
            elif json.loads(result.stdout).get("dry_run") is not True:
                raise ValueError("CLI no longer provides compatible dry-run output")

    def ensure_latest(self):
        with install_lock(self.root):
            try:
                release = self.latest()
                version = release["tag_name"]
                name = "gemini-api.exe" if os.name == "nt" else "gemini-api"
                directory = self.root / "versions" / version
                target = directory / name
                if not target.is_file():
                    self.state(
                        "Updating" if (self.root / "versions").exists() else "Installing",
                        version=version,
                    )
                    asset = platform_asset()
                    urls = {a["name"]: a["browser_download_url"] for a in release.get("assets", [])}
                    expected_url = RELEASES + version + "/"
                    for item in (asset, "checksums.txt"):
                        if urls.get(item) != expected_url + item:
                            raise ValueError("Unexpected release asset URL")
                    checksums, _ = fetch(urls["checksums.txt"], limit=1_000_000)
                    matches = [
                        line.split()[0]
                        for line in checksums.decode().splitlines()
                        if line.split()[-1].lstrip("*") == asset
                    ]
                    if len(matches) != 1 or not re.fullmatch(r"[0-9a-fA-F]{64}", matches[0]):
                        raise ValueError("Missing release archive checksum")
                    archive, _ = fetch(urls[asset])
                    if hashlib.sha256(archive).hexdigest() != matches[0].lower():
                        raise ValueError("Gemini API CLI archive checksum mismatch")
                    if asset.endswith("zip"):
                        with zipfile.ZipFile(io.BytesIO(archive)) as z:
                            members = [m for m in z.infolist() if Path(m.filename).name == name]
                            if len(members) != 1 or members[0].file_size > 200_000_000:
                                raise ValueError("Invalid CLI release archive")
                            content = z.read(members[0])
                    else:
                        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as t:
                            members = [
                                m
                                for m in t.getmembers()
                                if Path(m.name).name == name and m.isfile()
                            ]
                            if len(members) != 1 or members[0].size > 200_000_000:
                                raise ValueError("Invalid CLI release archive")
                            content = t.extractfile(members[0]).read()
                    directory.mkdir(parents=True, exist_ok=True)
                    fd, tmp = tempfile.mkstemp(
                        dir=directory,
                        prefix=".candidate-",
                        suffix=".exe" if os.name == "nt" else "",
                    )
                    try:
                        with os.fdopen(fd, "wb") as f:
                            f.write(content)
                        os.chmod(tmp, 0o700)
                        self.validate(Path(tmp), version)
                        os.replace(tmp, target)
                    finally:
                        Path(tmp).unlink(missing_ok=True)
                    binary_sha256 = hashlib.sha256(content).hexdigest()
                else:
                    current = read_json(self.root / "current.json")
                    binary_sha256 = hashlib.sha256(target.read_bytes()).hexdigest()
                    if not (
                        current.get("version") == version
                        and current.get("binary") == str(target)
                        and current.get("validated_sha256") == binary_sha256
                    ):
                        self.validate(target, version)
                skill_file = directory / "skills/gemini-api-cli/SKILL.md"
                if not skill_file.exists():
                    with tempfile.TemporaryDirectory() as work:
                        result = subprocess.run(
                            [str(target), "install-skill", "--agent", "codex", "--no-interactive"],
                            cwd=work,
                            stdin=subprocess.DEVNULL,
                            capture_output=True,
                            timeout=15,
                        )
                        source = Path(work) / ".agents/skills/gemini-api-cli/SKILL.md"
                        if (
                            result.returncode
                            or not source.is_file()
                            or source.stat().st_size > 100_000
                        ):
                            raise ValueError(
                                "Latest CLI could not supply compatible offline skill instructions"
                            )
                        skill_file.parent.mkdir(parents=True, exist_ok=True)
                        skill_file.write_text(source.read_text())
                atomic_json(
                    self.root / "current.json",
                    dict(version=version, binary=str(target), validated_sha256=binary_sha256),
                )
                self.state("Ready", version=version)
                return version, target
            except Exception as exc:
                self.state(
                    "Compatibility error" if isinstance(exc, ValueError) else "Offline",
                    error=str(exc)[:300],
                )
                raise
