"""Opt-in local model review seats for Ollama, LM Studio, MLX, and llama.cpp.

Only loopback requests on 127.0.0.1 are permitted; prompts stay on this machine.
Supports multiple distinct qualified local models at once (for example, two
different Ollama models on port 11434, or mixing Ollama, LM Studio, MLX, and
llama.cpp).
"""

from __future__ import annotations

import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import time
from typing import Any

from .ballot import parse_ballot_from_text

SUPPORTED_ENGINES = ("ollama", "lmstudio", "mlx", "llama.cpp")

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


def _managed_server_port(engine: str) -> int | None:
    try:
        path = Path.home() / ".superqode" / "servers" / f"{engine}.json"
        if not path.is_file() or path.is_symlink():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        port = data.get("port")
        if isinstance(port, int) and 1 <= port <= 65535:
            return port
    except (OSError, ValueError, TypeError):
        pass
    return None


def engine_port(engine: str | None = "ollama") -> int:
    eng = normalize_engine(engine)
    env_var = ENGINE_PORT_ENVS[eng]
    if env_var in os.environ and os.environ[env_var].strip():
        return int(os.environ[env_var])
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


def _openai_identity(engine: str, model: str, port: int) -> str:
    return hashlib.sha256(f"{engine}:{port}:{model}".encode("utf-8")).hexdigest()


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
            return copy
    except (ValueError, TypeError, KeyError):
        pass
    return None


def _save_registry(records: list[dict[str, Any]]) -> None:
    reg_path = _registry_path()
    reg_path.parent.mkdir(parents=True, exist_ok=True)
    if records:
        reg_path.write_text(json.dumps(records))
        _path().write_text(json.dumps(records[-1]))
    else:
        reg_path.unlink(missing_ok=True)
        _path().unlink(missing_ok=True)


def qualified_all() -> list[dict[str, Any]]:
    records: dict[str, dict[str, Any]] = {}
    for candidate_path in (_registry_path(), _path()):
        try:
            raw = json.loads(candidate_path.read_text())
        except (OSError, ValueError):
            continue
        items = raw if isinstance(raw, list) else [raw]
        for item in items:
            valid = _valid_record(item)
            if valid:
                records[valid["id"]] = valid
    return sorted(records.values(), key=lambda r: float(r.get("checked", 0)))


def qualified_for(member_id: str) -> dict[str, Any] | None:
    for record in reversed(qualified_all()):
        if record["id"] == member_id:
            return record
    return None


def qualified() -> dict[str, Any] | None:
    items = qualified_all()
    return items[-1] if items else None


def clear_qualified(member_id: str | None = None) -> None:
    if not member_id:
        _registry_path().unlink(missing_ok=True)
        _path().unlink(missing_ok=True)
        return
    remaining = [r for r in qualified_all() if r["id"] != member_id]
    _save_registry(remaining)


def _api(method: str, body: dict[str, Any] | None = None, timeout: int = 5) -> dict[str, Any]:
    connection = http.client.HTTPConnection("127.0.0.1", engine_port("ollama"), timeout=timeout)
    try:
        connection.request(
            "POST" if body else "GET",
            "/api/" + method,
            json.dumps(body) if body else None,
            {"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("Check the running Ollama server and installed model.")
        data = json.loads(response.read(4_000_000))
        if not isinstance(data, dict) or data.get("error"):
            raise ValueError("Unexpected Ollama response.")
        return data
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError("Start Ollama on this machine at 127.0.0.1:11434 and retry.") from exc
    finally:
        connection.close()


def _openai_api(
    engine: str,
    path: str,
    body: dict[str, Any] | None = None,
    timeout: int = 5,
    port: int | None = None,
) -> dict[str, Any]:
    eng = normalize_engine(engine)
    target_port = engine_port(eng) if port is None else port
    label = engine_label(eng)
    connection = http.client.HTTPConnection("127.0.0.1", target_port, timeout=timeout)
    try:
        headers = {"Content-Type": "application/json"} if body is not None else {}
        connection.request(
            "POST" if body is not None else "GET",
            path,
            json.dumps(body) if body is not None else None,
            headers,
        )
        response = connection.getresponse()
        raw = response.read(4_000_000)
        if response.status != 200:
            raise ValueError(f"Check the running {label} server on 127.0.0.1:{target_port}.")
        data = json.loads(raw)
        if not isinstance(data, dict) or data.get("error"):
            raise ValueError(f"Unexpected {label} response.")
        return data
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError(
            f"Start {label} on this machine at 127.0.0.1:{target_port} and retry."
        ) from exc
    finally:
        connection.close()


def _is_chat_model_id(name: str) -> bool:
    lower = name.lower()
    return bool(name.strip()) and not any(
        tok in lower for tok in ("embed", "embedding", "rerank", "whisper", "tts", "bge-")
    )


def _installed(model: str, engine: str = "ollama") -> str:
    eng = normalize_engine(engine)
    if eng == "ollama":
        rows = _api("tags").get("models", [])
        row = next((r for r in rows if r.get("name") == model), None)
        if not row or not re.fullmatch("[0-9a-f]{64}", row.get("digest", "")):
            raise ValueError("Select an installed Ollama model by its exact name and tag.")
        show = _api("show", {"model": model})
        if (
            any(r.get("remote_model") or r.get("remote_host") for r in (show, row))
            or "cloud" in model.lower()
            or "completion" not in show.get("capabilities", [])
        ):
            raise ValueError("Choose local weights with completion support.")
        return row["digest"]

    port = engine_port(eng)
    data = _openai_api(eng, "/v1/models", timeout=5, port=port)
    rows = data.get("data", []) if isinstance(data.get("data"), list) else []
    ids = [str(r.get("id") or "").strip() for r in rows if isinstance(r, dict)]
    if model not in ids:
        raise ValueError(f"Select a loaded {engine_label(eng)} model on 127.0.0.1:{port}.")
    if "cloud" in model.lower():
        raise ValueError("Choose local weights rather than a cloud route.")
    return _openai_identity(eng, model, port)


def _clean_reply(text: str) -> str:
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", text, flags=re.IGNORECASE).strip()
    fence = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", cleaned, flags=re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    return cleaned


def _ask(model: str, prompt: str, timeout: int, *, engine: str = "ollama") -> str:
    eng = normalize_engine(engine)
    if eng == "ollama":
        answer = _api(
            "generate",
            {
                "model": model,
                "prompt": prompt,
                "format": "json",
                "stream": False,
                "think": False,
                "options": {"temperature": 0, "num_ctx": 16384, "num_predict": 2048},
            },
            timeout=timeout,
        )
        if not answer.get("done") or answer.get("done_reason") == "length":
            raise ValueError("Incomplete review. Use a model with more context.")
        return str(answer.get("response", ""))

    port = engine_port(eng)
    answer = _openai_api(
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
    )
    choices = answer.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ValueError(f"{engine_label(eng)} returned an empty response.")
    first = choices[0]
    if first.get("finish_reason") == "length":
        raise ValueError("Incomplete review. Increase context length or choose a larger window.")
    message = first.get("message") if isinstance(first, dict) else {}
    content = message.get("content", "") if isinstance(message, dict) else ""
    return _clean_reply(str(content))


def qualify(model: str, engine: str = "ollama") -> dict[str, Any]:
    eng = normalize_engine(engine)
    started = time.monotonic()
    # A failed re-test for this model must remove its previous entry.
    existing = [
        r
        for r in qualified_all()
        if not (r.get("model") == model and r.get("engine", "ollama") == eng)
    ]
    _save_registry(existing)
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
    record = dict(
        engine=eng,
        requested_context=16384,
        model=model,
        port=engine_port(eng),
        family=str(family),
        id=member,
        digest=digest,
        checked=time.time(),
        elapsed_ms=round(1000 * (time.monotonic() - started)),
    )
    existing = [r for r in existing if r["id"] != member]
    existing.append(record)
    _save_registry(existing)
    return record


def check_model(member: str) -> dict[str, Any]:
    """Verify the pinned local weights without a generation or a download."""
    record = qualified_for(member)
    eng = normalize_engine(record.get("engine", "ollama")) if record else "ollama"
    if (
        not record
        or record.get("port", engine_port(eng)) != engine_port(eng)
        or record["id"] != member
        or _installed(record["model"], engine=eng) != record["digest"]
    ):
        raise ValueError("Local reviewer is missing, expired or changed. Qualify it again.")
    return record


def invoke(member: str, prompt: str, timeout: int) -> str:
    if member.startswith("local-write-"):
        from .local_writer import check

        record = check(member)
    else:
        record = check_model(member)
    eng = normalize_engine(record.get("engine", "ollama"))
    result = _ask(record["model"], prompt, timeout, engine=eng)
    if _installed(record["model"], engine=eng) != record["digest"]:
        raise ValueError("Local reviewer changed during review.")
    return result


def discover_local_engines() -> dict[str, Any]:
    """Inspect Ollama, LM Studio, MLX, and llama.cpp loopback servers and loaded models."""
    from superqode.local.engines import (
        detect_llama_cpp,
        detect_lmstudio,
        detect_mlx_lm,
        detect_ollama,
    )
    from .local_writer import qualified as qualified_writer, qualified_all as qualified_writers

    detectors = {
        "ollama": detect_ollama,
        "lmstudio": detect_lmstudio,
        "mlx": detect_mlx_lm,
        "llama.cpp": detect_llama_cpp,
    }
    engines_out: list[dict[str, Any]] = []
    for eng in SUPPORTED_ENGINES:
        port = engine_port(eng)
        status = detectors[eng]()
        running = bool(status.running)
        installed = bool(status.installed)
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
                "version": status.version,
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
