"""Publish a notarized macOS DMG to GitHub Releases (default) or legacy GoDaddy FTPS.

Default operation is read-only. Credentials come from `gh` CLI (GitHub Releases)
or from an external 0600 file / environment variables (legacy FTPS); they are
never interpreted as shell commands or printed.
"""

import argparse
import ftplib
import hashlib
import io
import os
from pathlib import Path
import plistlib
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import tomllib
import urllib.request
import uuid


ROOT = Path(__file__).resolve().parents[3]
PUBLIC = "https://superqode.dev/downloads/macos"
GITHUB_REPO = "SuperagenticAI/superqode"
GITHUB_PUBLIC = f"https://github.com/{GITHUB_REPO}/releases"
DEFAULT_CONFIG = Path.home() / ".env.macos-release"
CONFIG_FIELDS = (
    "FTP_HOST",
    "FTP_USER",
    "FTP_PASSWORD",
    "FTP_REMOTE_DIR",
    "FTP_PORT",
    "MACOS_SIGNING_IDENTITY",
    "MACOS_NOTARY_PROFILE",
)


def load_config(path=None, *, environ=None):
    environ = os.environ if environ is None else environ
    config = {}
    selected = path or environ.get("SUPERQODE_MACOS_RELEASE_CONFIG")
    path = Path(selected).expanduser() if selected else DEFAULT_CONFIG
    if selected or path.exists():
        if path.stat().st_mode & 0o077:
            raise ValueError(f"Restrict credential file access first: chmod 600 {path}")
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, separator, value = line.partition("=")
            if not separator:
                raise ValueError("Each configuration line must use KEY=value")
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            config[key.strip()] = value
    for key in CONFIG_FIELDS:
        if key in environ:
            config[key] = environ[key]
    for key in ("FTP_HOST", "FTP_USER", "FTP_PASSWORD", "FTP_REMOTE_DIR"):
        if not config.get(key):
            raise ValueError(f"Missing configuration field: {key}")
        if "\r" in config[key] or "\n" in config[key]:
            raise ValueError(f"Invalid newline in {key}")
    if "://" in config["FTP_HOST"]:
        raise ValueError("FTP_HOST must be a hostname, without ftp:// or a path")
    if config["FTP_REMOTE_DIR"].rstrip("/").split("/")[-1] != "macos":
        raise ValueError("FTP_REMOTE_DIR must point to the macos folder, not latest")
    return config


def automatic_dmg(root=ROOT):
    """Use the source release metadata, never file modification times."""
    app_dir = root / "apps/macos"
    info = plistlib.loads((app_dir / "resources/Info.plist").read_bytes())
    version = info["CFBundleShortVersionString"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Source app version must use X.Y.Z")
    dmg = app_dir / "release" / f"SuperQode-{version}-arm64.dmg"
    if not dmg.is_file():
        raise ValueError(f"No DMG for source version {version}; build and notarize it first")
    packaged = app_dir / "release/SuperQode.app/Contents/Info.plist"
    if packaged.exists():
        actual = plistlib.loads(packaged.read_bytes())
        for field in ("CFBundleShortVersionString", "CFBundleVersion"):
            if actual.get(field) != info.get(field):
                raise ValueError(
                    "Packaged app metadata differs from source; rebuild before uploading"
                )
    return dmg


def default_release_tag(root=ROOT):
    """Resolve the unified GitHub release tag (vX.Y.Z) from pyproject.toml."""
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    version = data["project"]["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("Package version in pyproject.toml must use X.Y.Z")
    return f"v{version}"


def validate_dmg(dmg):
    env = dict(os.environ)
    env.setdefault("DEVELOPER_DIR", "/Applications/Xcode.app/Contents/Developer")
    for command in (
        ["codesign", "--verify", "--strict", str(dmg)],
        ["xcrun", "stapler", "validate", str(dmg)],
        ["spctl", "--assess", "--type", "open", "--context", "context:primary-signature", str(dmg)],
    ):
        subprocess.run(command, check=True, env=env)


def checksum_line(digest, filename):
    return f"{digest}  {filename}\n".encode()


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


# ---------------------------------------------------------------------------
# GitHub Releases publisher (default)
# ---------------------------------------------------------------------------


def find_gh():
    gh = shutil.which("gh")
    if gh:
        return gh
    for candidate in ("/opt/homebrew/bin/gh", "/usr/local/bin/gh"):
        if Path(candidate).is_file():
            return candidate
    raise ValueError("GitHub CLI (gh) not found. Install it with: brew install gh")


def check_github(repo=GITHUB_REPO, *, gh=None):
    gh = gh or find_gh()
    subprocess.run([gh, "auth", "status"], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([gh, "repo", "view", repo], check=True, stdout=subprocess.DEVNULL)
    print(f"Verified GitHub CLI access to {repo}")


def prepare_github_assets(dmg, digest, staging_dir):
    """Stage versioned and stable latest DMG files with matching SHA-256 manifests."""
    versioned_dmg = staging_dir / dmg.name
    versioned_sha = staging_dir / f"{dmg.name}.sha256"
    latest_dmg = staging_dir / "SuperQode-arm64.dmg"
    latest_sha = staging_dir / "SuperQode-arm64.dmg.sha256"

    shutil.copy2(dmg, versioned_dmg)
    versioned_sha.write_bytes(checksum_line(digest, dmg.name))
    shutil.copy2(dmg, latest_dmg)
    latest_sha.write_bytes(checksum_line(digest, "SuperQode-arm64.dmg"))
    return [versioned_dmg, versioned_sha, latest_dmg, latest_sha]


def publish_github(dmg, tag, digest, *, repo=GITHUB_REPO, gh=None, root=ROOT):
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise ValueError(f"Expected a vX.Y.Z release tag, got: {tag}")
    gh = gh or find_gh()
    with tempfile.TemporaryDirectory(prefix="superqode-gh-release-") as tmp:
        assets = prepare_github_assets(dmg, digest, Path(tmp))
        view = subprocess.run(
            [gh, "release", "view", tag, "-R", repo],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if view.returncode == 0:
            subprocess.run(
                [gh, "release", "upload", tag, *[str(p) for p in assets], "-R", repo, "--clobber"],
                check=True,
            )
            print(f"Uploaded macOS DMG assets to existing GitHub Release {tag}")
        else:
            notes_script = root / "scripts/changelog_notes.py"
            notes = f"SuperQode {tag.removeprefix('v')}"
            if notes_script.is_file():
                notes = subprocess.check_output(
                    [sys.executable, str(notes_script), tag], text=True, cwd=root
                )
            notes_file = Path(tmp) / "notes.md"
            notes_file.write_text(notes, encoding="utf-8")
            subprocess.run(
                [
                    gh,
                    "release",
                    "create",
                    tag,
                    *[str(p) for p in assets],
                    "-R",
                    repo,
                    "--verify-tag",
                    "--title",
                    tag.removeprefix("v"),
                    "--notes-file",
                    str(notes_file),
                ],
                check=True,
            )
            print(f"Created GitHub Release {tag} with macOS DMG assets")


def verify_github_public(tag, filename, digest, *, repo=GITHUB_REPO):
    base = f"https://github.com/{repo}/releases/download/{tag}"
    for name in (filename, "SuperQode-arm64.dmg"):
        url = f"{base}/{name}"
        sha_url = f"{url}.sha256"
        req_sha = urllib.request.Request(sha_url, headers={"Cache-Control": "no-cache"})
        with urllib.request.urlopen(req_sha, timeout=120) as response:
            if response.read(16385).strip() != checksum_line(digest, name).strip():
                raise ValueError(f"GitHub checksum mismatch: {sha_url}")
        req_dmg = urllib.request.Request(url, headers={"Cache-Control": "no-cache"})
        with urllib.request.urlopen(req_dmg, timeout=300) as response:
            actual = hashlib.sha256()
            while chunk := response.read(1024 * 1024):
                actual.update(chunk)
            if actual.hexdigest() != digest:
                raise ValueError(f"GitHub DMG mismatch: {url}")
        print(f"Verified GitHub Release DMG and checksum: {url}")


def promote_github_latest(tag, *, repo=GITHUB_REPO, gh=None):
    """Mark a GitHub Release as Latest only after its notarized DMG is verified live."""
    gh = gh or find_gh()
    subprocess.run(
        [gh, "release", "edit", tag, "-R", repo, "--latest"],
        check=True,
    )
    print(f"Promoted GitHub Release {tag} to Latest")


def update_homebrew_cask(tap_dir, mac_version, release_tag, digest):
    """Update version and sha256 in a local SuperagenticAI/homebrew-tap checkout."""
    cask = Path(tap_dir).expanduser().resolve() / "Casks/superqode.rb"
    if not cask.is_file():
        raise ValueError(f"Homebrew cask not found: {cask}")
    pkg_version = release_tag.removeprefix("v")
    text = cask.read_text(encoding="utf-8")
    if mac_version == pkg_version:
        version_line = f'  version "{pkg_version}"'
        url_line = '  url "https://github.com/SuperagenticAI/superqode/releases/download/v#{version}/SuperQode-#{version}-#{arch}.dmg"'
    else:
        version_line = f'  version "{mac_version},{pkg_version}"'
        url_line = '  url "https://github.com/SuperagenticAI/superqode/releases/download/v#{version.csv.second}/SuperQode-#{version.csv.first}-#{arch}.dmg"'
    text = re.sub(r'^  version ".*"$', version_line, text, count=1, flags=re.MULTILINE)
    text = re.sub(r'^  sha256 ".*"$', f'  sha256 "{digest}"', text, count=1, flags=re.MULTILINE)
    text = re.sub(
        r'^  url "https://github\.com/SuperagenticAI/superqode/releases/download/.*",?$',
        url_line,
        text,
        count=1,
        flags=re.MULTILINE,
    )
    cask.write_text(text, encoding="utf-8")
    print(f"Updated Homebrew cask: {cask}")


# ---------------------------------------------------------------------------
# Legacy GoDaddy FTPS publisher (preserved for compatibility)
# ---------------------------------------------------------------------------


def connect(config):
    ftp = ftplib.FTP_TLS(context=ssl.create_default_context(), timeout=60)
    try:
        ftp.connect(config["FTP_HOST"], int(config.get("FTP_PORT", "21")))
        ftp.login(config["FTP_USER"], config["FTP_PASSWORD"])
        ftp.prot_p()
        ftp.cwd(config["FTP_REMOTE_DIR"])
        return ftp
    except BaseException:
        ftp.close()
        raise


def read_remote(ftp, name):
    output = io.BytesIO()

    def append(chunk):
        if output.tell() + len(chunk) > 16384:
            raise ValueError("Remote checksum file unexpectedly exceeds 16 KB")
        output.write(chunk)

    ftp.retrbinary(f"RETR {name}", append)
    return output.getvalue()


def check_destination(ftp):
    base = ftp.pwd()
    print(f"Connected using encrypted FTPS. Remote directory: {base}")
    ftp.cwd("latest")
    names = {name.rsplit("/", 1)[-1] for name in ftp.nlst()}
    required = {"SuperQode-arm64.dmg", "SuperQode-arm64.dmg.sha256"}
    if not required.issubset(names):
        raise ValueError("Destination does not contain the expected latest release files")
    checksum = read_remote(ftp, "SuperQode-arm64.dmg.sha256").decode().strip()
    if not re.fullmatch(r"[a-fA-F0-9]{64}\s+\*?SuperQode-arm64\.dmg", checksum):
        raise ValueError("Existing latest checksum has an unexpected format or filename")
    print(f"Found latest DMG and checksum: {checksum}")
    ftp.cwd(base)


def stage_and_promote(ftp, dmg, filename, digest):
    """Finish both transfers and verify remote bytes before replacing live names."""
    token = uuid.uuid4().hex
    temporary = f".{filename}.{token}.upload"
    checksum_name = f"{filename}.sha256"
    temporary_checksum = f".{checksum_name}.{token}.upload"
    try:
        with dmg.open("rb") as stream:
            ftp.storbinary(f"STOR {temporary}", stream, blocksize=1024 * 1024)
        remote_digest = hashlib.sha256()
        ftp.retrbinary(f"RETR {temporary}", remote_digest.update, blocksize=1024 * 1024)
        if remote_digest.hexdigest() != digest:
            raise ValueError("Uploaded DMG hash mismatch; live release files were not replaced")
        ftp.storbinary(f"STOR {temporary_checksum}", io.BytesIO(checksum_line(digest, filename)))
        if read_remote(ftp, temporary_checksum) != checksum_line(digest, filename):
            raise ValueError("Uploaded checksum mismatch; live release files were not replaced")
        ftp.rename(temporary, filename)
        ftp.rename(temporary_checksum, checksum_name)
    finally:
        for name in (temporary, temporary_checksum):
            try:
                ftp.delete(name)
            except ftplib.error_perm:
                pass


def publish(ftp, dmg, version, digest):
    base = ftp.pwd()
    filename = dmg.name
    names = {name.rsplit("/", 1)[-1] for name in ftp.nlst()}
    if version not in names:
        ftp.mkd(version)
    ftp.cwd(version)
    names = {name.rsplit("/", 1)[-1] for name in ftp.nlst()}
    if filename in names or f"{filename}.sha256" in names:
        actual = hashlib.sha256()
        ftp.retrbinary(f"RETR {filename}", actual.update, blocksize=1024 * 1024)
        if actual.hexdigest() != digest or read_remote(ftp, f"{filename}.sha256") != checksum_line(
            digest, filename
        ):
            raise ValueError(
                "Versioned release already exists with different content; refusing overwrite"
            )
        print(f"Versioned release {version} already matches; preserving it")
    else:
        stage_and_promote(ftp, dmg, filename, digest)
        print(f"Uploaded versioned release {version}")
    ftp.cwd(base)
    ftp.cwd("latest")
    stage_and_promote(ftp, dmg, "SuperQode-arm64.dmg", digest)
    print("Published latest DMG and checksum")
    ftp.cwd(base)


def verify_public(version, digest):
    for directory, filename in (
        (version, f"SuperQode-{version}-arm64.dmg"),
        ("latest", "SuperQode-arm64.dmg"),
    ):
        url = f"{PUBLIC}/{directory}/{filename}"
        for suffix in (".sha256", ""):
            request = urllib.request.Request(
                f"{url}{suffix}?verify={uuid.uuid4().hex}",
                headers={"Cache-Control": "no-cache"},
            )
            with urllib.request.urlopen(request, timeout=120) as response:
                if suffix:
                    if response.read(16385).strip() != checksum_line(digest, filename).strip():
                        raise ValueError(f"Public checksum mismatch: {url}.sha256")
                else:
                    actual = hashlib.sha256()
                    while chunk := response.read(1024 * 1024):
                        actual.update(chunk)
                    if actual.hexdigest() != digest:
                        raise ValueError(f"Public DMG mismatch: {url}")
        print(f"Verified public DMG and checksum: {url}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--target",
        choices=("github", "ftps"),
        default="github",
        help="Publish destination: GitHub Releases (default) or legacy GoDaddy FTPS",
    )
    parser.add_argument(
        "--repo",
        default=GITHUB_REPO,
        help=f"GitHub repository for --target github (default: {GITHUB_REPO})",
    )
    parser.add_argument(
        "--tag",
        help="GitHub release tag (defaults to v<pyproject.toml version>)",
    )
    parser.add_argument(
        "--no-promote-latest",
        action="store_true",
        help="Upload DMG assets to --tag without changing GitHub's Latest release pointer",
    )
    parser.add_argument(
        "--update-tap",
        type=Path,
        help="Optional local path to SuperagenticAI/homebrew-tap to update Casks/superqode.rb",
    )
    parser.add_argument(
        "--config", type=Path, help="External credentials file for legacy FTPS mode"
    )
    parser.add_argument(
        "--upload",
        nargs="?",
        const="auto",
        metavar="NOTARIZED_DMG",
        help="Upload the current app version automatically, or specify a DMG explicitly",
    )
    args = parser.parse_args()

    version = digest = dmg = None
    if args.upload:
        dmg = automatic_dmg() if args.upload == "auto" else Path(args.upload).expanduser().resolve()
        match = re.fullmatch(r"SuperQode-(\d+\.\d+\.\d+)-arm64\.dmg", dmg.name)
        if not match:
            raise ValueError("Expected SuperQode-X.Y.Z-arm64.dmg")
        version = match.group(1)
        print(f"Selected release: {dmg.name}")
        validate_dmg(dmg)
        digest = file_digest(dmg)

    if args.target == "github":
        check_github(args.repo)
        if args.upload:
            tag = args.tag or default_release_tag()
            publish_github(dmg, tag, digest, repo=args.repo)
            verify_github_public(tag, dmg.name, digest, repo=args.repo)
            if not args.no_promote_latest:
                promote_github_latest(tag, repo=args.repo)
            if args.update_tap:
                update_homebrew_cask(args.update_tap, version, tag, digest)
        else:
            print("Read-only GitHub release check passed. No files changed.")
        return

    config = load_config(args.config)
    with connect(config) as ftp:
        check_destination(ftp)
        if args.upload:
            publish(ftp, dmg, version, digest)
    if args.upload:
        verify_public(version, digest)
    else:
        print("Read-only connection check passed. No files changed on the server.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Server messages can echo account details. Keep credentials out of logs.
        if isinstance(error, ValueError):
            print(f"Error: {error}", file=sys.stderr)
        else:
            print(
                f"Release operation failed ({type(error).__name__}). No credentials logged.",
                file=sys.stderr,
            )
        sys.exit(1)
