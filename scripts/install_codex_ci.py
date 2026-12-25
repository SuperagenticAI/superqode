"""Install the official Linux x86_64 Codex binary in a disposable CI runner."""

import hashlib
import json
import os
import shutil
import tarfile
from pathlib import Path
from urllib.request import urlopen


def main():
    version = os.environ["CODEX_VERSION"]
    release = "latest" if version == "latest" else f"tags/rust-v{version}"
    with urlopen(
        f"https://api.github.com/repos/openai/codex/releases/{release}", timeout=30
    ) as response:
        metadata = json.load(response)
    name = "codex-x86_64-unknown-linux-musl"
    asset = next(item for item in metadata["assets"] if item["name"] == name + ".tar.gz")
    folder = Path(os.environ["RUNNER_TEMP"]) / "codex-cli"
    folder.mkdir(exist_ok=True)
    archive = folder / "codex.tar.gz"
    with urlopen(asset["browser_download_url"], timeout=120) as source, archive.open("wb") as out:
        shutil.copyfileobj(source, out)
    with archive.open("rb") as stream:
        if asset["digest"] != "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest():
            raise ValueError("Release archive digest mismatch")
    target = folder / "codex"
    with tarfile.open(archive) as bundle:
        member = next(m for m in bundle if m.isfile() and Path(m.name).name in {name, "codex"})
        with bundle.extractfile(member) as binary, target.open("wb") as out:
            shutil.copyfileobj(binary, out)
    target.chmod(0o755)
    with Path(os.environ["GITHUB_PATH"]).open("a") as path:
        print(folder, file=path)


if __name__ == "__main__":
    main()
