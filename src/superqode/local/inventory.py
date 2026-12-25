"""Inventory of models already downloaded on this machine.

Sources: the Ollama API (tags and loaded models), the Hugging Face hub
cache (including mlx-community artifacts), and the LM Studio models
directory. Recommendations prefer models the user already has, because the
best model is often the one that needs no 20GB download.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

PROBE_TIMEOUT = 1.5


@dataclass
class LocalModel:
    model_id: str  # e.g. "ollama:gemma4:12b-mlx" or "hf:mlx-community/gemma-4-12B-it-4bit"
    source: str  # ollama | hf | lmstudio
    size_gb: Optional[float] = None
    loaded: bool = False  # currently resident in an engine

    @property
    def bare_id(self) -> str:
        return self.model_id.split(":", 1)[1] if ":" in self.model_id else self.model_id


def _ollama_base() -> str:
    base = os.environ.get("OLLAMA_HOST", "").strip() or "http://localhost:11434"
    if base.endswith("/v1"):
        base = base[:-3]
    return base.rstrip("/")


def _ollama_models(path: str) -> List[dict]:
    try:
        request = Request(
            f"{_ollama_base()}{path}", headers={"User-Agent": "SuperQode"}, method="GET"
        )
        with urlopen(request, timeout=PROBE_TIMEOUT) as response:  # noqa: S310
            payload = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, OSError, ValueError, json.JSONDecodeError):
        return []
    models = payload.get("models", []) if isinstance(payload, dict) else []
    return [m for m in models if isinstance(m, dict)]


def list_ollama_models() -> List[LocalModel]:
    loaded_names = set()
    for item in _ollama_models("/api/ps"):
        name = str(item.get("model") or item.get("name") or "").strip()
        if name:
            loaded_names.add(name)
    out: List[LocalModel] = []
    for item in _ollama_models("/api/tags"):
        name = str(item.get("model") or item.get("name") or "").strip()
        if not _chat_model(name) or remote_route(item):
            continue
        size = item.get("size")
        out.append(
            LocalModel(
                model_id=f"ollama:{name}",
                source="ollama",
                size_gb=round(size / (1024**3), 1) if isinstance(size, (int, float)) else None,
                loaded=name in loaded_names,
            )
        )
    return out


def _hf_cache_root() -> Path:
    from .storage import cache_directory

    return cache_directory()


def _cache_dir_model_id(entry: Path) -> str:
    # models--org--name -> org/name
    raw = entry.name[len("models--") :]
    return raw.replace("--", "/", 1)


def _cache_has_weights(entry: Path) -> bool:
    snapshots = entry / "snapshots"
    if snapshots.is_symlink() or not snapshots.is_dir():
        return False
    for snap in snapshots.iterdir():
        if snap.is_symlink() or not snap.is_dir():
            continue
        for pattern in ("*.safetensors", "*.gguf", "*.npz"):
            if any(snap.glob(pattern)):
                return True
    return False


def _dir_size_gb(entry: Path) -> Optional[float]:
    # Cache entries can contain user-created links to protected folders. Never
    # recurse into those directories or stat external file targets for inventory.
    try:
        if entry.is_symlink():
            return None
        total = 0
        seen = set()
        pending = [entry]
        while pending:
            directory = pending.pop()
            for path in directory.iterdir():
                # Check the link itself before asking for any target metadata.
                if path.is_symlink():
                    continue
                if path.is_dir():
                    pending.append(path)
                elif path.is_file():
                    info = path.stat()
                    identity = (info.st_dev, info.st_ino)
                    if identity not in seen:
                        total += info.st_size
                        seen.add(identity)
        return round(total / (1024**3), 1)
    except OSError:
        return None


def list_hf_models(limit: int = 200) -> List[LocalModel]:
    root = _hf_cache_root()
    if not root.is_dir():
        return []
    out: List[LocalModel] = []
    for entry in sorted(root.glob("models--*")):
        if entry.is_symlink() or not entry.is_dir() or not _cache_has_weights(entry):
            continue
        model_id = _cache_dir_model_id(entry)
        out.append(
            LocalModel(
                model_id=f"hf:{model_id}",
                source="hf",
                size_gb=_dir_size_gb(entry),
            )
        )
        if len(out) >= limit:
            break
    return out


def _lmstudio_models_root() -> Optional[Path]:
    for candidate in (
        Path.home() / ".lmstudio" / "models",
        Path.home() / ".cache" / "lm-studio" / "models",
    ):
        if not candidate.is_symlink() and candidate.is_dir():
            return candidate
    return None


def list_lmstudio_models(limit: int = 200) -> List[LocalModel]:
    root = _lmstudio_models_root()
    if root is None:
        return []
    out: List[LocalModel] = []
    # LM Studio lays out models as <publisher>/<model>/<files>
    for publisher in sorted(p for p in root.iterdir() if not p.is_symlink() and p.is_dir()):
        for model_dir in sorted(
            m for m in publisher.iterdir() if not m.is_symlink() and m.is_dir()
        ):
            out.append(
                LocalModel(
                    model_id=f"lmstudio:{publisher.name}/{model_dir.name}",
                    source="lmstudio",
                    size_gb=_dir_size_gb(model_dir),
                )
            )
            if len(out) >= limit:
                return out
    return out


def _chat_model(model: str) -> bool:
    """Coding and chat models. Embedding, rerank and cloud routes stay out of the picker."""
    from superqode.providers.local.base import is_embedding_model

    if not model or len(model) > 4096 or any(ord(char) < 32 for char in model):
        return False
    if is_embedding_model(model, model):
        return False
    return "cloud" not in model.lower()


def _get_json(url: str, timeout: float = 2):
    request = Request(url, headers={"User-Agent": "SuperQode"}, method="GET")
    with urlopen(request, timeout=timeout) as response:  # noqa: S310
        return json.loads(response.read(2_000_000))


def _ollama_manifest_root() -> Path:
    override = os.environ.get("OLLAMA_MODELS", "").strip()
    if override:
        return Path(override).expanduser() / "manifests"
    return Path.home() / ".ollama" / "models" / "manifests"


def _lmstudio_model_roots() -> List[Path]:
    return [
        Path.home() / ".lmstudio" / "models",
        Path.home() / ".cache" / "lm-studio" / "models",
    ]


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        return False
    return True


def remote_route(item: dict) -> bool:
    return bool(item.get("remote_host") or item.get("remote_model") or item.get("remote"))


def check_ollama_placement(model):
    """Confirm the selected alias again immediately before use, without inference."""
    from .servers import SPECS

    port = SPECS["ollama"].default_port
    payload = json.dumps({"model": model}).encode()
    request = Request(
        f"http://127.0.0.1:{port}/api/show",
        data=payload,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(request, timeout=4) as response:
            info = json.loads(response.read(4_000_000))
    except (OSError, ValueError) as exc:
        raise ValueError(
            "Ollama could not confirm this model. Start the server and refresh."
        ) from exc
    if not _chat_model(model) or not isinstance(info, dict) or not info or remote_route(info):
        raise ValueError("Choose an installed Ollama model without an upstream route.")
    return info


def ollama_advertised_models() -> List[dict]:
    """Models the local Ollama server will run by name.

    Uses the same ``/api/tags`` library as the terminal picker. Loopback only.
    An empty list means the server did not answer, not that the disk is empty.
    """
    for base in ("http://127.0.0.1:11434", "http://localhost:11434"):
        try:
            payload = _get_json(base + "/api/tags")
        except (HTTPError, URLError, OSError, ValueError, json.JSONDecodeError):
            continue
        loaded = {}
        remote = set()
        try:
            running = _get_json(base + "/api/ps")
            for item in running.get("models", []) if isinstance(running, dict) else []:
                name = str(item.get("model") or item.get("name") or "").strip()
                if name:
                    if remote_route(item):
                        remote.add(name)
                    loaded[name] = item.get("context_length")
        except (HTTPError, URLError, OSError, ValueError, json.JSONDecodeError):
            pass
        rows = []
        for item in payload.get("models", []) if isinstance(payload, dict) else []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("model") or item.get("name") or "").strip()
            if not _chat_model(name) or remote_route(item) or name in remote:
                continue
            size = item.get("size")
            rows.append(
                {
                    "engine": "ollama",
                    "model": name,
                    "name": name,
                    "loaded": name in loaded,
                    "metadata": {"loaded_context": loaded.get(name), "size_bytes": size},
                    "advertised": True,
                    "on_disk": True,
                    "size_gb": round(size / (1024**3), 1)
                    if isinstance(size, (int, float))
                    else None,
                }
            )
        return rows
    return []


def _ollama_name(parts: tuple) -> str:
    # manifests/<registry>/<namespace>/<repository>/<tag>
    if len(parts) < 4:
        return ""
    namespace, tag = parts[1:-1], parts[-1]
    if not tag or any(not piece or piece in {".", ".."} for piece in (*namespace, tag)):
        return ""
    if namespace[:1] == ("library",) and len(namespace) == 2:
        return f"{namespace[1]}:{tag}"
    return "/".join(namespace) + ":" + tag


def ollama_disk_models(limit: int = 200) -> List[dict]:
    """Installed Ollama models from the on-disk manifest library."""
    root = _ollama_manifest_root()
    if root.is_symlink() or not root.is_dir():
        return []
    rows = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file() or not _inside(path, root):
            continue
        try:
            name = _ollama_name(path.relative_to(root).parts)
        except ValueError:
            continue
        if not _chat_model(name):
            continue
        # Manifest names alone don't distinguish a remote alias from local weights.
        try:
            if path.stat().st_size > 2_000_000:
                continue
            manifest = json.loads(path.read_bytes())
            if not isinstance(manifest, dict) or remote_route(manifest):
                continue
            layers = manifest.get("layers", [])
            if not isinstance(layers, list) or any(
                not isinstance(layer, dict) or remote_route(layer) for layer in layers
            ):
                continue
            size = sum(
                layer["size"]
                for layer in layers
                if type(layer.get("size")) is int and layer["size"] > 0
            )
        except (OSError, ValueError):
            continue
        rows.append(
            {
                "engine": "ollama",
                "model": name,
                "name": name,
                "loaded": False,
                "advertised": False,
                "on_disk": True,
                "size_gb": round(size / 1024**3, 1) if size else None,
                "metadata": {"size_bytes": size or None},
            }
        )
        if len(rows) >= limit:
            break
    return rows


def lmstudio_advertised_models() -> List[dict]:
    """Downloaded LM Studio models reported by its local API, including unloaded ones."""
    from urllib.error import HTTPError as _HTTPError

    from superqode.local.servers import SPECS

    port = SPECS["lmstudio"].default_port
    answered = False
    for path in ("/api/v1/models", "/v1/models"):
        try:
            _get_json(f"http://127.0.0.1:{port}{path}")
            answered = True
            break
        except _HTTPError:
            answered = True
            break
        except (URLError, OSError, ValueError, json.JSONDecodeError):
            continue
    if not answered:
        return []
    try:
        from superqode.local.lmstudio_api import models as lm_models

        listed = lm_models()
    except (OSError, ValueError, URLError):
        return []
    rows = []
    for row in listed:
        if not isinstance(row, dict):
            continue
        key = row.get("key")
        if not isinstance(key, str) or not _chat_model(key) or remote_route(row):
            continue
        size = row.get("size_bytes") or row.get("size")
        rows.append(
            {
                "engine": "lmstudio",
                "model": key,
                "name": key.split("/")[-1] or key,
                "loaded": bool(row.get("loaded_instances")),
                "requires_load": row.get("loaded_instances") == [] and not row.get("openai_only"),
                "advertised": True,
                "on_disk": True,
                "size_gb": round(size / (1024**3), 1) if isinstance(size, (int, float)) else None,
                "metadata": row,
            }
        )
    return rows


def _weight_files(directory: Path, root: Path):
    for pattern in ("*.gguf", "*.safetensors"):
        for path in directory.rglob(pattern):
            if path.is_symlink() or not path.is_file() or not _inside(path, root):
                continue
            yield path


def lmstudio_disk_models(limit: int = 200) -> List[dict]:
    """Weights already stored in LM Studio's model directory."""
    rows = []
    seen = set()
    for root in _lmstudio_model_roots():
        if root.is_symlink() or not root.is_dir():
            continue
        publishers = sorted(p for p in root.iterdir() if not p.is_symlink() and p.is_dir())
        for publisher in publishers:
            model_dirs = sorted(m for m in publisher.iterdir() if not m.is_symlink() and m.is_dir())
            for model_dir in model_dirs:
                files = list(_weight_files(model_dir, root))
                gguf = [path for path in files if path.suffix.lower() == ".gguf"]
                keys = (
                    [path.relative_to(root).as_posix() for path in gguf]
                    if gguf
                    else [f"{publisher.name}/{model_dir.name}"]
                    if files
                    else []
                )
                for key in keys:
                    if key in seen or not _chat_model(key):
                        continue
                    seen.add(key)
                    rows.append(
                        {
                            "engine": "lmstudio",
                            "model": key,
                            "name": Path(key).name,
                            "loaded": False,
                            "advertised": False,
                            "on_disk": True,
                            "size_gb": None,
                        }
                    )
                    if len(rows) >= limit:
                        return rows
    return rows


def mlx_disk_models() -> List[dict]:
    """Find complete cached MLX text snapshots without contacting the Hub."""
    from huggingface_hub import scan_cache_dir
    from huggingface_hub.errors import CacheNotFound

    try:
        cache = scan_cache_dir(_hf_cache_root())
    except (CacheNotFound, OSError):
        return []
    rows = []
    for repo in sorted(cache.repos, key=lambda entry: entry.repo_id):
        if repo.repo_type != "model" or not _chat_model(repo.repo_id):
            continue
        for revision in sorted(repo.revisions, key=lambda entry: entry.last_modified, reverse=True):
            root = revision.snapshot_path
            try:
                config = json.loads((root / "config.json").read_text())
                names = {file.file_name for file in revision.files}
                if (
                    not isinstance(config, dict)
                    or not config.get("model_type")
                    or config.get("auto_map")
                ):
                    continue
                if config.get("vision_config") or "tokenizer.json" not in names:
                    continue
                if "model.safetensors.index.json" in names:
                    index = json.loads((root / "model.safetensors.index.json").read_text())
                    required = set(index.get("weight_map", {}).values())
                    if not required or not required <= names:
                        continue
                elif "model.safetensors" not in names:
                    continue
            except (OSError, ValueError, AttributeError, TypeError):
                continue
            rows.append(
                {
                    "engine": "mlx",
                    "model": str(root),
                    "name": repo.repo_id,
                    "advertised": False,
                    "publisher": repo.repo_id.partition("/")[0],
                    "revision": revision.commit_hash,
                    "metadata": {**config, "size_bytes": revision.size_on_disk},
                }
            )
            break
    return rows


def gguf_choices(status):
    """Keep GGUF files separate from a running server's selected model."""
    import hashlib

    from .servers import discover_gguf_models, SPECS

    rows = []
    running = bool(status.get("running"))
    if running:
        try:
            models = _get_json(f"http://127.0.0.1:{SPECS['llama.cpp'].default_port}/v1/models")
        except (OSError, ValueError):
            models = {}
        for row in models.get("data", []) if isinstance(models, dict) else []:
            if (
                isinstance(row, dict)
                and not remote_route(row)
                and _chat_model(str(row.get("id") or ""))
            ):
                rows.append((str(row["id"]), str(row["id"]), True, None))
    else:
        for item in discover_gguf_models():
            path = Path(item["path"])
            if path.is_symlink() or not _chat_model(path.name) or "-of-" in path.name:
                continue
            try:
                if not path.is_file():
                    continue
                size = path.stat().st_size
            except OSError:
                continue
            rows.append((str(path), path.name, False, round(size / 1024**3, 2)))
    return [
        {
            "engine": "llama.cpp",
            "model": model,
            "name": name,
            "id": hashlib.sha256(("llama.cpp\n" + model).encode()).hexdigest()[:24],
            "advertised": served,
            "on_disk": not served,
            "size_gb": size,
            "server_installed": bool(status.get("installed") or running),
            "server_running": running,
        }
        for model, name, served, size in rows
    ]


def installed_chat_models() -> List[dict]:
    """Ollama and LM Studio chat models already on this Mac.

    A running server is listed first, with the same names the terminal picker
    uses. Models that are only on disk stay selectable so a stopped server does
    not turn into a download prompt.
    """
    import hashlib

    rows = []
    seen = set()
    for row in (
        ollama_advertised_models()
        + ollama_disk_models()
        + lmstudio_advertised_models()
        + lmstudio_disk_models()
        + mlx_disk_models()
    ):
        identity = (row["engine"], row["model"])
        if identity in seen:
            continue
        seen.add(identity)
        digest = hashlib.sha256((row["engine"] + "\n" + row["model"]).encode()).hexdigest()[:24]
        rows.append({**row, "id": digest})
    return rows


def inventory_models() -> List[LocalModel]:
    """All locally available models, deduplicated, Ollama first."""
    seen = set()
    out: List[LocalModel] = []
    for model in list_ollama_models() + list_hf_models() + list_lmstudio_models():
        if model.model_id in seen:
            continue
        seen.add(model.model_id)
        out.append(model)
    return out


__all__ = [
    "LocalModel",
    "installed_chat_models",
    "inventory_models",
    "list_hf_models",
    "list_lmstudio_models",
    "list_ollama_models",
    "lmstudio_advertised_models",
    "lmstudio_disk_models",
    "ollama_advertised_models",
    "ollama_disk_models",
]
