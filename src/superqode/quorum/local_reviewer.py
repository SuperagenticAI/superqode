"""Opt-in local model review seats for Ollama, LM Studio, MLX, and llama.cpp.

Only loopback requests on 127.0.0.1 are permitted; prompts stay on this machine.
Supports multiple distinct qualified local models at once (for example, two
different Ollama models on port 11434, or mixing Ollama, LM Studio, MLX, and
llama.cpp).
"""

from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import socket
import tempfile
import threading
import time
from typing import Any, Iterator

from .adapters import InvocationCancelled
from .ballot import parse_ballot_from_text

SUPPORTED_ENGINES = ("ollama", "lmstudio", "mlx", "llama.cpp")

MAX_LOCAL_RESPONSE_BYTES = 4_000_000

ENGINE_LABELS: dict[str, str] = {
    "ollama": "Ollama",
    "lmstudio": "LM Studio",
    "mlx": "MLX",
    "llama.cpp": "llama.cpp",
}

ENGINE_DEFAULT_PORTS: dict[str, int] = {
    "ollama": 11434,
    "lmstudio": 1234,
    "mlx": 8080,
    "llama.cpp": 8081,
}

ENGINE_PORT_ENVS: dict[str, str] = {
    "ollama": "SUPERQODE_OLLAMA_PORT",
    "lmstudio": "SUPERQODE_LMSTUDIO_PORT",
    "mlx": "SUPERQODE_MLX_PORT",
    "llama.cpp": "SUPERQODE_LLAMACPP_PORT",
}

ENGINE_START_HINTS: dict[str, str] = {
    "ollama": "Start Ollama app or run: ollama serve",
    "lmstudio": "Open LM Studio and start the local server on port 1234 (or run: lms server start)",
    "mlx": "Start an MLX server in Local AI or run: superqode local serve mlx --model <model>",
    "llama.cpp": "Start llama-server in Local AI or run: llama-server -m <model.gguf> --port 8081",
}


def normalize_engine(engine: str | None) -> str:
    raw = str(engine or "ollama").strip().lower()
    aliases = {
        "": "ollama",
        "ollama": "ollama",
        "lmstudio": "lmstudio",
        "lm-studio": "lmstudio",
        "lm_studio": "lmstudio",
        "mlx": "mlx",
        "mlx-lm": "mlx",
        "mlx_lm": "mlx",
        "llama.cpp": "llama.cpp",
        "llamacpp": "llama.cpp",
        "llama_cpp": "llama.cpp",
        "llama-cpp": "llama.cpp",
    }
    if raw not in aliases:
        raise ValueError(
            f"Unsupported local engine: {engine!r}. Choose ollama, lmstudio, mlx, or llama.cpp."
        )
    return aliases[raw]


def engine_label(engine: str | None) -> str:
    try:
        key = normalize_engine(engine)
    except ValueError:
        return "Local"
    return ENGINE_LABELS[key]


def _validate_port(raw: Any, engine: str) -> int:
    try:
        port = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid loopback port for {engine}: {raw!r}.") from exc
    if not (1 <= port <= 65535):
        raise ValueError(f"Loopback port for {engine} must be between 1 and 65535 (got {port}).")
    return port


def _managed_server_port(engine: str) -> int | None:
    try:
        path = Path.home() / ".superqode" / "servers" / f"{engine}.json"
        if not path.is_file() or path.is_symlink():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        port = data.get("port")
        if isinstance(port, int) and not isinstance(port, bool) and 1 <= port <= 65535:
            return port
    except (OSError, ValueError, TypeError):
        pass
    return None


def engine_port(engine: str | None = "ollama") -> int:
    eng = normalize_engine(engine)
    env_var = ENGINE_PORT_ENVS[eng]
    if env_var in os.environ and os.environ[env_var].strip():
        return _validate_port(os.environ[env_var].strip(), eng)
    if eng != "ollama":
        managed = _managed_server_port(eng)
        if managed is not None:
            return managed
    return ENGINE_DEFAULT_PORTS[eng]


def _path() -> Path:
    from .engine import default_quorum_state_root

    return default_quorum_state_root() / "ollama-reviewer.json"


def _registry_path() -> Path:
    return _path().with_name("local-reviewers.json")


def _identity_ledger_path() -> Path:
    return _path().with_name("local-seat-identities.json")


def record_seat_identities(records: list[dict[str, Any]]) -> None:
    """Persist seat_id -> canonical endpoint/model/weight keys durably across expiry/clears.

    Never drops historical entries on clear or TTL expiry so standalone reviews can
    still reject self-review after a local writer's temporary qualification expires.
    """
    if not records:
        return
    ledger_path = _identity_ledger_path()
    with registry_lock(ledger_path):
        ledger: dict[str, list[str]] = {}
        try:
            raw = json.loads(ledger_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for k, v in raw.items():
                    if isinstance(v, list):
                        ledger[str(k)] = [str(item) for item in v if item]
        except (OSError, ValueError, TypeError):
            pass
        changed = False
        for rec in records:
            if not isinstance(rec, dict) or not rec.get("id"):
                continue
            sid = str(rec["id"]).strip().lower()
            keys = sorted(set(ledger.get(sid, ())) | canonical_identities(rec))
            if keys and ledger.get(sid) != keys:
                ledger[sid] = keys
                changed = True
        if not changed:
            return
        ledger_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, tmp_name = tempfile.mkstemp(dir=ledger_path.parent, prefix=".idledger-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(ledger, handle)
            os.chmod(tmp_name, 0o600)
            os.replace(tmp_name, ledger_path)
        finally:
            if os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass


def _raw_registry_records(path: Path) -> list[dict[str, Any]]:
    """Read raw seat records from a registry or legacy JSON file without TTL filtering."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return []
    if isinstance(raw, dict) and isinstance(raw.get("records"), list):
        items = raw["records"]
    elif isinstance(raw, list):
        items = raw
    elif isinstance(raw, dict):
        items = [raw]
    else:
        return []
    return [item for item in items if isinstance(item, dict) and item.get("id")]


def known_identities_for(member_id: str) -> set[str]:
    """Return durable canonical endpoint/model/weight keys ever recorded for `member_id`.

    Consults both the append-only identity ledger and raw (even expired) registry files
    so expired or cleared local writers still cannot self-review through another engine.
    """
    sid = str(member_id or "").strip().lower()
    if not sid:
        return set()
    keys: set[str] = set()
    ledger_path = _identity_ledger_path()
    with registry_lock(ledger_path):
        try:
            raw = json.loads(ledger_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                items = raw.get(sid)
                if isinstance(items, list):
                    keys.update(str(x) for x in items if x)
        except (OSError, ValueError, TypeError):
            pass
    base = _path()
    for candidate in (
        _registry_path(),
        base,
        base.with_name("local-writers.json"),
        base.with_name("ollama-writer.json"),
    ):
        for rec in _raw_registry_records(candidate):
            if str(rec.get("id") or "").strip().lower() == sid:
                keys |= canonical_identities(rec)
    return keys


def _lock_path(reg_path: Path) -> Path:
    return reg_path.with_suffix(".lock")


@contextmanager
def registry_lock(reg_path: Path) -> Iterator[None]:
    """Cross-process exclusive lock for atomic local seat registry updates."""
    lock_file = _lock_path(reg_path)
    lock_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(str(lock_file), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def read_registry_state(
    reg_path: Path, legacy_path: Path, validator
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Read a registry file + optional legacy single-record file with generation metadata."""
    meta: dict[str, Any] = {"generation": 0, "clear_all_generation": 0, "cleared_ids": {}}
    records: dict[str, dict[str, Any]] = {}
    has_modern_file = False
    try:
        raw = json.loads(reg_path.read_text(encoding="utf-8"))
        has_modern_file = True
        if isinstance(raw, dict) and "records" in raw:
            meta["generation"] = int(raw.get("generation") or 0)
            meta["clear_all_generation"] = int(raw.get("clear_all_generation") or 0)
            cleared = raw.get("cleared_ids")
            if isinstance(cleared, dict):
                meta["cleared_ids"] = {str(k): int(v) for k, v in cleared.items()}
            items = raw.get("records") if isinstance(raw.get("records"), list) else []
        elif isinstance(raw, list):
            items = raw
        else:
            items = [raw]
        for item in items:
            valid = validator(item)
            if valid:
                records[valid["id"]] = valid
    except (OSError, ValueError, TypeError):
        pass

    if not has_modern_file:
        try:
            raw_legacy = json.loads(legacy_path.read_text(encoding="utf-8"))
            items = raw_legacy if isinstance(raw_legacy, list) else [raw_legacy]
            for item in items:
                valid = validator(item)
                if valid:
                    records[valid["id"]] = valid
        except (OSError, ValueError, TypeError):
            pass

    ordered = sorted(records.values(), key=lambda r: float(r.get("checked", 0)))
    # Opportunistically backfill any pre-existing legacy or expired records into the
    # append-only identity ledger before a subsequent prune or clear can remove them.
    raw_seen = _raw_registry_records(reg_path) + _raw_registry_records(legacy_path)
    if raw_seen:
        record_seat_identities(raw_seen)
    return ordered, meta


def write_registry_state(
    reg_path: Path,
    legacy_path: Path,
    records: list[dict[str, Any]],
    meta: dict[str, Any],
) -> None:
    """Atomically write the registry envelope and keep the legacy pointer in sync."""
    # Always harvest pre-existing raw records (including legacy single-file or expired
    # entries) into the durable identity ledger BEFORE overwriting or unlinking them.
    harvested = _raw_registry_records(reg_path) + _raw_registry_records(legacy_path) + list(records)
    if harvested:
        record_seat_identities(harvested)

    reg_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    envelope = {
        "generation": int(meta.get("generation") or 0),
        "clear_all_generation": int(meta.get("clear_all_generation") or 0),
        "cleared_ids": dict(meta.get("cleared_ids") or {}),
        "records": records,
    }
    fd, tmp_name = tempfile.mkstemp(dir=reg_path.parent, prefix=".reg-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(envelope, handle)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, reg_path)
    finally:
        if os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass

    if records:
        fd2, tmp_legacy = tempfile.mkstemp(dir=legacy_path.parent, prefix=".leg-")
        try:
            with os.fdopen(fd2, "w", encoding="utf-8") as handle:
                json.dump(records[-1], handle)
            os.chmod(tmp_legacy, 0o600)
            os.replace(tmp_legacy, legacy_path)
        finally:
            if os.path.exists(tmp_legacy):
                try:
                    os.unlink(tmp_legacy)
                except OSError:
                    pass
    else:
        legacy_path.unlink(missing_ok=True)


def _openai_identity(engine: str, model: str, port: int) -> str:
    return hashlib.sha256(f"{engine}:{port}:{model}".encode("utf-8")).hexdigest()


def canonical_identities(record: dict[str, Any] | None) -> set[str]:
    """Return all canonical endpoint/model/weight keys for a local seat.

    Always includes `loopback:127.0.0.1:<port>:<model>` (including `:latest` alias)
    for EVERY engine (native Ollama and OpenAI-compatible servers alike), plus
    `ollama:<sha256>` when native Ollama supplies a weight digest. Two seats conflict
    whenever their identity sets intersect.
    """
    if not isinstance(record, dict):
        return set()
    eng = normalize_engine(record.get("engine", "ollama"))
    model = str(record.get("model") or "").strip().lower()
    digest = str(record.get("digest") or "").strip().lower()
    port = record.get("port")
    if port is None:
        try:
            port = engine_port(eng)
        except ValueError:
            port = ENGINE_DEFAULT_PORTS.get(eng, 0)
    keys: set[str] = set()
    if model:
        keys.add(f"loopback:127.0.0.1:{int(port)}:{model}")
        if ":" not in model:
            keys.add(f"loopback:127.0.0.1:{int(port)}:{model}:latest")
        elif model.endswith(":latest"):
            keys.add(f"loopback:127.0.0.1:{int(port)}:{model[:-7]}")
    if eng == "ollama" and re.fullmatch(r"[0-9a-f]{64}", digest):
        keys.add(f"ollama:{digest}")
    return keys


def canonical_identity(record: dict[str, Any] | None) -> str:
    """Return primary loopback endpoint/model identity string for UI & serialization."""
    if not isinstance(record, dict):
        return ""
    eng = normalize_engine(record.get("engine", "ollama"))
    model = str(record.get("model") or "").strip().lower()
    port = record.get("port")
    if port is None:
        try:
            port = engine_port(eng)
        except ValueError:
            port = ENGINE_DEFAULT_PORTS.get(eng, 0)
    if model:
        norm = model[:-7] if model.endswith(":latest") else model
        return f"loopback:127.0.0.1:{int(port)}:{norm}"
    digest = str(record.get("digest") or "").strip().lower()
    return f"ollama:{digest}" if digest else ""


def _valid_record(record: Any) -> dict[str, Any] | None:
    if not isinstance(record, dict):
        return None
    try:
        eng = normalize_engine(record.get("engine", "ollama"))
        expected_port = engine_port(eng)
        if (
            0 <= time.time() - record["checked"] < 86400
            and record.get("port", expected_port) == expected_port
            and record["model"]
            and record["id"] == "local-" + record["digest"][:16]
        ):
            copy = dict(record)
            copy["engine"] = eng
            copy["canonical_identity"] = canonical_identity(copy)
            copy["canonical_identities"] = sorted(canonical_identities(copy))
            return copy
    except (ValueError, TypeError, KeyError):
        pass
    return None


def _save_registry(records: list[dict[str, Any]], meta: dict[str, Any] | None = None) -> None:
    reg_path = _registry_path()
    legacy = _path()
    with registry_lock(reg_path):
        _, current_meta = read_registry_state(reg_path, legacy, _valid_record)
        write_registry_state(reg_path, legacy, records, meta or current_meta)


def qualified_all() -> list[dict[str, Any]]:
    reg_path = _registry_path()
    legacy = _path()
    with registry_lock(reg_path):
        records, _ = read_registry_state(reg_path, legacy, _valid_record)
        return records


def qualified_for(member_id: str) -> dict[str, Any] | None:
    for record in reversed(qualified_all()):
        if record["id"] == member_id:
            return record
    return None


def qualified() -> dict[str, Any] | None:
    items = qualified_all()
    return items[-1] if items else None


def clear_qualified(member_id: str | None = None) -> None:
    reg_path = _registry_path()
    legacy = _path()
    with registry_lock(reg_path):
        records, meta = read_registry_state(reg_path, legacy, _valid_record)
        next_gen = int(meta.get("generation") or 0) + 1
        meta["generation"] = next_gen
        if not member_id:
            meta["clear_all_generation"] = next_gen
            write_registry_state(reg_path, legacy, [], meta)
            return
        cleared = dict(meta.get("cleared_ids") or {})
        cleared[member_id] = next_gen
        meta["cleared_ids"] = cleared
        remaining = [r for r in records if r["id"] != member_id]
        write_registry_state(reg_path, legacy, remaining, meta)


def _loopback_json_request(
    port: int,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    timeout: int | float = 5,
    label: str = "Local server",
    connect_error: str = "",
    status_error: str = "",
    cancel_event: Any = None,
) -> dict[str, Any]:
    """Strict 127.0.0.1 loopback JSON request with no proxies, no redirects,
    bounded size, enforced wall-clock deadline across all body reads, and prompt
    cancellation interruption.
    """
    valid_port = _validate_port(port, label)
    if cancel_event is not None and cancel_event.is_set():
        raise InvocationCancelled(f"{label} request was cancelled.")

    budget_s = max(0.05, float(timeout))
    deadline = time.monotonic() + budget_s
    connection = http.client.HTTPConnection("127.0.0.1", valid_port, timeout=budget_s)
    done = threading.Event()
    aborted_reason: list[str] = []
    sock_lock = threading.Lock()
    tracked_socks: list[socket.socket] = []

    def _track_sock(sock: Any) -> None:
        if sock is None:
            return
        with sock_lock:
            if sock not in tracked_socks:
                tracked_socks.append(sock)

    def _abort_socket() -> None:
        # Single-owner cleanup: background watchdog ONLY calls thread-safe SHUT_RDWR
        # to wake blocked syscalls; the main thread owns connection.close() in `finally:`.
        with sock_lock:
            socks = list(tracked_socks)
        for sock in socks:
            try:
                if sock.fileno() != -1:
                    sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def _watchdog() -> None:
        while not done.wait(0.025):
            if cancel_event is not None and cancel_event.is_set():
                aborted_reason.append("cancelled")
                _abort_socket()
                return
            if time.monotonic() >= deadline:
                aborted_reason.append("timeout")
                _abort_socket()
                return

    watcher = threading.Thread(target=_watchdog, daemon=True)
    watcher.start()

    try:
        connection.connect()
        _track_sock(getattr(connection, "sock", None))
        headers = {"Content-Type": "application/json"} if body is not None else {}
        connection.request(
            "POST" if body is not None else "GET",
            path,
            json.dumps(body) if body is not None else None,
            headers,
        )
        _track_sock(getattr(connection, "sock", None))
        if cancel_event is not None and cancel_event.is_set():
            raise InvocationCancelled(f"{label} request was cancelled.")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"{label} timed out.")
        if connection.sock is not None:
            connection.sock.settimeout(max(0.05, remaining))
        response = connection.getresponse()
        resp_sock = getattr(getattr(getattr(response, "fp", None), "raw", None), "_sock", None)
        _track_sock(resp_sock)
        if cancel_event is not None and cancel_event.is_set():
            raise InvocationCancelled(f"{label} request was cancelled.")
        if 300 <= response.status < 400:
            raise ValueError(
                f"{label} returned an HTTP redirect ({response.status}); redirects are rejected."
            )

        chunks: list[bytes] = []
        total_read = 0
        active_sock = resp_sock or getattr(connection, "sock", None)
        while True:
            if response.isclosed():
                break
            if not response.chunked and response.length == 0:
                break
            if cancel_event is not None and cancel_event.is_set():
                raise InvocationCancelled(f"{label} request was cancelled.")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"{label} timed out while reading response body.")
            if active_sock is not None:
                try:
                    if active_sock.fileno() != -1:
                        active_sock.settimeout(max(0.05, remaining))
                except OSError:
                    pass
            to_read = min(65_536, (MAX_LOCAL_RESPONSE_BYTES + 1) - total_read)
            chunk = response.read1(to_read)
            if not chunk:
                break
            total_read += len(chunk)
            if total_read > MAX_LOCAL_RESPONSE_BYTES:
                raise ValueError(
                    f"{label} response exceeded the {MAX_LOCAL_RESPONSE_BYTES // 1_000_000} MB safety limit."
                )
            chunks.append(chunk)
            if not response.chunked and response.length == 0:
                break

        if (cancel_event is not None and cancel_event.is_set()) or "cancelled" in aborted_reason:
            raise InvocationCancelled(f"{label} request was cancelled.")
        if "timeout" in aborted_reason or time.monotonic() >= deadline:
            raise TimeoutError(f"{label} exceeded deadline.")

        raw = b"".join(chunks)
        if response.status != 200:
            raise ValueError(
                status_error or f"Check the running {label} server on 127.0.0.1:{valid_port}."
            )
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("error"):
            raise ValueError(f"Unexpected {label} response.")
        if cancel_event is not None and cancel_event.is_set():
            raise InvocationCancelled(f"{label} request was cancelled.")
        return data
    except InvocationCancelled:
        raise
    except (OSError, http.client.HTTPException, TimeoutError) as exc:
        if (cancel_event is not None and cancel_event.is_set()) or "cancelled" in aborted_reason:
            raise InvocationCancelled(f"{label} request was cancelled.") from None
        if (
            "timeout" in aborted_reason
            or isinstance(exc, TimeoutError)
            or time.monotonic() >= deadline
        ):
            raise ValueError(
                f"{label} timed out on 127.0.0.1:{valid_port} after {budget_s:.1f}s."
            ) from exc
        raise ValueError(
            connect_error or f"Start {label} on this machine at 127.0.0.1:{valid_port} and retry."
        ) from exc
    except json.JSONDecodeError as exc:
        if (cancel_event is not None and cancel_event.is_set()) or "cancelled" in aborted_reason:
            raise InvocationCancelled(f"{label} request was cancelled.") from None
        if "timeout" in aborted_reason or time.monotonic() >= deadline:
            raise ValueError(
                f"{label} timed out on 127.0.0.1:{valid_port} after {budget_s:.1f}s."
            ) from exc
        raise ValueError(f"Invalid JSON response from {label} on 127.0.0.1:{valid_port}.") from exc
    finally:
        done.set()
        watcher.join(timeout=1.0)
        try:
            connection.close()
        except OSError:
            pass


def _api(
    method: str,
    body: dict[str, Any] | None = None,
    timeout: int = 5,
    *,
    cancel_event: Any = None,
) -> dict[str, Any]:
    port = engine_port("ollama")
    return _loopback_json_request(
        port,
        "/api/" + method,
        body=body,
        timeout=timeout,
        label="Ollama",
        connect_error=f"Start Ollama on this machine at 127.0.0.1:{port} and retry.",
        status_error="Check the running Ollama server and installed model.",
        cancel_event=cancel_event,
    )


def _openai_api(
    engine: str,
    path: str,
    body: dict[str, Any] | None = None,
    timeout: int = 5,
    port: int | None = None,
    *,
    cancel_event: Any = None,
) -> dict[str, Any]:
    eng = normalize_engine(engine)
    target_port = engine_port(eng) if port is None else _validate_port(port, eng)
    label = engine_label(eng)
    return _loopback_json_request(
        target_port,
        path,
        body=body,
        timeout=timeout,
        label=label,
        connect_error=f"Start {label} on this machine at 127.0.0.1:{target_port} and retry.",
        status_error=f"Check the running {label} server on 127.0.0.1:{target_port}.",
        cancel_event=cancel_event,
    )


def _is_chat_model_id(name: str) -> bool:
    lower = name.lower()
    return bool(name.strip()) and not any(
        tok in lower for tok in ("embed", "embedding", "rerank", "whisper", "tts", "bge-")
    )


def _model_identity_matches(requested: str, returned: Any, *, engine: str) -> bool:
    if returned is None:
        return True
    ret = str(returned).strip()
    if not ret:
        return True
    req = str(requested).strip()
    if ret == req or ret.lower() == req.lower():
        return True
    if engine == "ollama":
        req_norm = req if ":" in req else f"{req}:latest"
        ret_norm = ret if ":" in ret else f"{ret}:latest"
        if req_norm.lower() == ret_norm.lower():
            return True
    # Only allow local weight-file basename matching (e.g. llama-server returning
    # /models/foo.gguf for requested foo.gguf), never namespace-qualified org/model IDs.
    weight_exts = (".gguf", ".bin", ".safetensors")
    req_is_bare_file = "/" not in req and req.lower().endswith(weight_exts)
    ret_is_bare_file = "/" not in ret and ret.lower().endswith(weight_exts)
    if req_is_bare_file and "/" in ret and Path(ret).name.lower() == req.lower():
        return True
    if ret_is_bare_file and "/" in req and Path(req).name.lower() == ret.lower():
        return True
    return False


def _call_api(
    method: str, body: dict[str, Any] | None = None, timeout: int = 5, *, cancel_event: Any = None
) -> dict[str, Any]:
    if cancel_event is not None:
        return _api(method, body, timeout, cancel_event=cancel_event)
    if body is None and timeout == 5:
        return _api(method)
    if timeout == 5:
        return _api(method, body)
    return _api(method, body, timeout)


def _call_openai_api(
    engine: str,
    path: str,
    body: dict[str, Any] | None = None,
    timeout: int = 5,
    port: int | None = None,
    *,
    cancel_event: Any = None,
) -> dict[str, Any]:
    if cancel_event is not None:
        return _openai_api(
            engine, path, body, timeout=timeout, port=port, cancel_event=cancel_event
        )
    if body is None:
        return _openai_api(engine, path, timeout=timeout, port=port)
    return _openai_api(engine, path, body, timeout=timeout, port=port)


def _installed(model: str, engine: str = "ollama", *, cancel_event: Any = None) -> str:
    eng = normalize_engine(engine)
    if eng == "ollama":
        rows = _call_api("tags", cancel_event=cancel_event).get("models", [])
        row = next((r for r in rows if r.get("name") == model), None)
        if not row or not re.fullmatch("[0-9a-f]{64}", row.get("digest", "")):
            raise ValueError("Select an installed Ollama model by its exact name and tag.")
        show = _call_api("show", {"model": model}, cancel_event=cancel_event)
        if (
            any(r.get("remote_model") or r.get("remote_host") for r in (show, row))
            or "cloud" in model.lower()
            or "completion" not in show.get("capabilities", [])
        ):
            raise ValueError("Choose local weights with completion support.")
        return row["digest"]

    port = engine_port(eng)
    data = _call_openai_api(eng, "/v1/models", timeout=5, port=port, cancel_event=cancel_event)
    rows = data.get("data", []) if isinstance(data.get("data"), list) else []
    ids = [str(r.get("id") or "").strip() for r in rows if isinstance(r, dict)]
    if model not in ids:
        raise ValueError(f"Select a loaded {engine_label(eng)} model on 127.0.0.1:{port}.")
    if "cloud" in model.lower():
        raise ValueError("Choose local weights rather than a cloud route.")
    return _openai_identity(eng, model, port)


def _clean_reply(text: str) -> str:
    if not isinstance(text, str):
        raise ValueError("Local model returned a non-text response.")
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()
    if re.search(r"</?think\b", cleaned, flags=re.IGNORECASE):
        raise ValueError(
            "Incomplete thinking response: unterminated <think> section cannot be accepted."
        )
    fence = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, flags=re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    if not cleaned:
        raise ValueError("Local model returned an empty final response.")
    return cleaned


def _ask(
    model: str,
    prompt: str,
    timeout: int,
    *,
    engine: str = "ollama",
    cancel_event: Any = None,
) -> str:
    eng = normalize_engine(engine)
    if eng == "ollama":
        answer = _call_api(
            "generate",
            {
                "model": model,
                "prompt": prompt,
                "format": "json",
                "stream": False,
                "think": False,
                "options": {"temperature": 0, "num_ctx": 16384, "num_predict": 4096},
            },
            timeout=timeout,
            cancel_event=cancel_event,
        )
        if not answer.get("done"):
            raise ValueError("Incomplete Ollama review. Use a model with more context.")
        done_reason = str(answer.get("done_reason") or "stop").strip().lower()
        if done_reason not in {"stop", "end_turn"}:
            raise ValueError(f"Incomplete Ollama review (done_reason={done_reason}).")
        if not _model_identity_matches(model, answer.get("model"), engine=eng):
            raise ValueError(
                f"Ollama responded with unexpected model {answer.get('model')!r} instead of {model!r}."
            )
        raw_resp = answer.get("response")
        if not isinstance(raw_resp, str) or not raw_resp.strip():
            raise ValueError("Ollama returned an empty response.")
        return _clean_reply(raw_resp)

    port = engine_port(eng)
    answer = _call_openai_api(
        eng,
        "/v1/chat/completions",
        {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": "Return only compact, valid JSON matching the requested schema. Keep reasoning very brief and emit no extra prose.",
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0,
            "max_tokens": 4096,
            "stream": False,
        },
        timeout=timeout,
        port=port,
        cancel_event=cancel_event,
    )
    if not _model_identity_matches(model, answer.get("model"), engine=eng):
        raise ValueError(
            f"{engine_label(eng)} responded with unexpected model {answer.get('model')!r} "
            f"instead of {model!r}."
        )
    choices = answer.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError(f"{engine_label(eng)} returned an empty response.")
    first = choices[0]
    if not isinstance(first, dict):
        raise ValueError(f"{engine_label(eng)} returned a malformed choice entry.")
    finish_reason = str(first.get("finish_reason") or "").strip().lower()
    if finish_reason == "length":
        raise ValueError("Incomplete review. Increase context length or choose a larger window.")
    if finish_reason not in {"stop", "end_turn"}:
        raise ValueError(
            f"Incomplete {engine_label(eng)} review (finish_reason={finish_reason or 'missing'})."
        )
    message = first.get("message")
    if not isinstance(message, dict):
        raise ValueError(f"{engine_label(eng)} returned a malformed message payload.")
    if message.get("tool_calls"):
        raise ValueError(
            f"{engine_label(eng)} returned tool calls instead of a final JSON response."
        )
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        if message.get("reasoning_content") or message.get("reasoning"):
            raise ValueError(
                f"{engine_label(eng)} returned only private reasoning without a final JSON answer. "
                "Increase token/context limit or choose another model."
            )
        raise ValueError(f"{engine_label(eng)} returned an empty assistant response.")
    return _clean_reply(content)


def qualify(model: str, engine: str = "ollama") -> dict[str, Any]:
    eng = normalize_engine(engine)
    started = time.monotonic()
    reg_path = _registry_path()
    legacy = _path()

    # Remove any prior seat for this exact (engine, model) and capture the current
    # generation counter inside the exclusive lock before starting slow inference.
    with registry_lock(reg_path):
        records, meta = read_registry_state(reg_path, legacy, _valid_record)
        start_clear_all = int(meta.get("clear_all_generation") or 0)
        start_gen = int(meta.get("generation") or 0)
        remaining = [
            r for r in records if not (r.get("model") == model and r.get("engine", "ollama") == eng)
        ]
        if len(remaining) != len(records):
            write_registry_state(reg_path, legacy, remaining, meta)

    digest = _installed(model, engine=eng)
    member = "local-" + digest[:16]
    prompt = (
        "Review this Python function. It must add two integers. app.py:1 def add(a,b): return a-b\n"
        'Return only JSON {"verdict":"APPROVE or REQUEST_CHANGES","blocking_issues":'
        '[{"severity":"high","location":"app.py:1","rationale":"specific error"}],"summary":"review"}.'
        "Use an empty issues list only if correct."
    )
    ballot = parse_ballot_from_text(member, "build", 1, _ask(model, prompt, 90, engine=eng))
    if (
        not ballot.is_valid
        or ballot.verdict != "REQUEST_CHANGES"
        or not any(
            issue.is_blocking() and "app.py" in issue.location and issue.rationale.strip()
            for issue in ballot.blocking_issues
        )
    ):
        raise ValueError(
            "The model missed the known defect or returned an invalid review. Try another model."
        )
    if _installed(model, engine=eng) != digest:
        raise ValueError("Model changed during qualification.")
    family = engine_label(eng)
    if eng == "ollama":
        family = (
            _api("show", {"model": model})
            .get("model_info", {})
            .get("general.architecture", model.split(":")[0])
        )
    port = engine_port(eng)
    record = dict(
        engine=eng,
        requested_context=16384,
        model=model,
        port=port,
        family=str(family),
        id=member,
        digest=digest,
        checked=time.time(),
        elapsed_ms=round(1000 * (time.monotonic() - started)),
    )
    record["canonical_identity"] = canonical_identity(record)

    # Re-read the latest registry under lock so concurrent qualifications and
    # removals are preserved and cleared seats are never resurrected.
    with registry_lock(reg_path):
        latest, latest_meta = read_registry_state(reg_path, legacy, _valid_record)
        if int(latest_meta.get("clear_all_generation") or 0) > start_clear_all:
            raise ValueError("Local seat registry was cleared while qualification was running.")
        cleared_gen = int((latest_meta.get("cleared_ids") or {}).get(member, 0))
        if cleared_gen > start_gen:
            raise ValueError("This local seat was removed while qualification was running.")
        updated = [
            r
            for r in latest
            if r["id"] != member
            and not (r.get("model") == model and r.get("engine", "ollama") == eng)
        ]
        updated.append(record)
        write_registry_state(reg_path, legacy, updated, latest_meta)
    return record


def check_model(member: str, *, cancel_event: Any = None) -> dict[str, Any]:
    """Verify the pinned local weights without a generation or a download."""
    record = qualified_for(member)
    eng = normalize_engine(record.get("engine", "ollama")) if record else "ollama"
    if (
        not record
        or record.get("port", engine_port(eng)) != engine_port(eng)
        or record["id"] != member
        or _installed(record["model"], engine=eng, cancel_event=cancel_event) != record["digest"]
    ):
        raise ValueError("Local reviewer is missing, expired or changed. Qualify it again.")
    return record


def invoke(member: str, prompt: str, timeout: int, *, cancel_event: Any = None) -> str:
    if member.startswith("local-write-"):
        from .local_writer import check

        record = check(member)
    else:
        record = check_model(member, cancel_event=cancel_event)
    eng = normalize_engine(record.get("engine", "ollama"))
    result = _ask(record["model"], prompt, timeout, engine=eng, cancel_event=cancel_event)
    if _installed(record["model"], engine=eng, cancel_event=cancel_event) != record["digest"]:
        raise ValueError("Local reviewer changed during review.")
    return result


def _engine_installed_locally(engine: str) -> bool:
    if engine == "ollama":
        return bool(shutil.which("ollama") or Path("/Applications/Ollama.app").exists())
    if engine == "lmstudio":
        return bool(
            shutil.which("lms")
            or Path("/Applications/LM Studio.app").exists()
            or (Path.home() / ".lmstudio").is_dir()
        )
    if engine == "mlx":
        return bool(shutil.which("mlx_lm.server") or _managed_server_port("mlx") is not None)
    if engine == "llama.cpp":
        return bool(
            shutil.which("llama-server")
            or shutil.which("llama-cli")
            or _managed_server_port("llama.cpp") is not None
        )
    return False


def discover_local_engines() -> dict[str, Any]:
    """Inspect Ollama, LM Studio, MLX, and llama.cpp strictly over 127.0.0.1 loopback."""
    from .local_writer import qualified as qualified_writer, qualified_all as qualified_writers

    engines_out: list[dict[str, Any]] = []
    for eng in SUPPORTED_ENGINES:
        port = engine_port(eng)
        installed = _engine_installed_locally(eng)
        running = False
        models: list[str] = []
        if eng == "ollama":
            try:
                rows = _api("tags", timeout=2).get("models", [])
                running = True
                installed = True
                for row in rows:
                    name = str(row.get("name") or "").strip()
                    if (
                        _is_chat_model_id(name)
                        and "cloud" not in name.lower()
                        and not row.get("remote_model")
                        and not row.get("remote_host")
                    ):
                        models.append(name)
            except ValueError:
                pass
        else:
            try:
                payload = _openai_api(eng, "/v1/models", timeout=2, port=port)
                running = True
                installed = True
                rows = payload.get("data", []) if isinstance(payload.get("data"), list) else []
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    mid = str(row.get("id") or "").strip()
                    if _is_chat_model_id(mid) and "cloud" not in mid.lower():
                        models.append(mid)
            except ValueError:
                pass
        engines_out.append(
            {
                "engine": eng,
                "label": ENGINE_LABELS[eng],
                "port": port,
                "installed": installed,
                "running": running,
                "version": None,
                "models": models,
                "start_hint": ENGINE_START_HINTS[eng],
            }
        )
    reviewers = qualified_all()
    writers = qualified_writers()
    return {
        "engines": engines_out,
        "qualified_reviewer": reviewers[-1] if reviewers else None,
        "qualified_writer": qualified_writer(),
        "qualified_reviewers": reviewers,
        "qualified_writers": writers,
    }
