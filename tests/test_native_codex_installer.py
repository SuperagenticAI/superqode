"""Exercise the Linux CI installer with an in-memory archive and no network."""

import hashlib
from io import BytesIO
import json
from pathlib import Path
import runpy
import tarfile

import pytest


@pytest.mark.parametrize("digest_valid", [True, False])
def test_install_native_archive(tmp_path, monkeypatch, digest_valid):
    name = "codex-x86_64-unknown-linux-musl"
    blob = BytesIO()
    with tarfile.open(fileobj=blob, mode="w:gz") as archive:
        item = tarfile.TarInfo(name)
        item.size = 4
        archive.addfile(item, BytesIO(b"test"))
    raw = blob.getvalue()
    asset = {
        "name": name + ".tar.gz",
        "digest": "sha256:" + hashlib.sha256(raw if digest_valid else b"wrong").hexdigest(),
        "browser_download_url": "https://example.invalid/archive",
    }

    def open_fixture(url, timeout):
        if url == asset["browser_download_url"]:
            return BytesIO(raw)
        assert url.endswith("/releases/tags/rust-v0.160.0")
        return BytesIO(json.dumps(dict(assets=[asset])).encode())

    monkeypatch.setattr("urllib.request.urlopen", open_fixture)
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("GITHUB_PATH", str(tmp_path / "ci-path"))
    monkeypatch.setenv("CODEX_VERSION", "0.160.0")
    installer = runpy.run_path(str(Path(__file__).parents[1] / "scripts/install_codex_ci.py"))[
        "main"
    ]
    target = tmp_path / "codex-cli" / "codex"
    if digest_valid:
        installer()
        assert target.read_bytes() == b"test"
        assert (tmp_path / "ci-path").read_text().strip() == str(target.parent)
    else:
        with pytest.raises(ValueError, match="digest mismatch"):
            installer()
        assert not target.exists()
