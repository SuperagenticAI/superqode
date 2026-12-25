"""Select a local setup without generation or downloads. Launch only on request."""

from __future__ import annotations

import os
from urllib.parse import urlsplit

from .guidance import NATIVE, PRIMARY, rank, recommend
from .hardware import detect_hardware
from .guardrails import build_guardrails
from .inventory import gguf_choices, installed_chat_models
from .servers import SPECS, get_manager


def preview(*, engine="", model="", harness="auto", task="code"):
    if engine and engine not in PRIMARY:
        raise ValueError("Choose Ollama, LM Studio, MLX or llama.cpp for quick start")
    if harness != "auto" and harness not in NATIVE:
        raise ValueError("Choose auto, core, silicon, pipy, workbench or rlm")
    manager = get_manager()
    hardware = detect_hardware()
    limits = build_guardrails(hardware)
    choices = []
    rows = installed_chat_models()
    if engine in ("", "mlx") and manager.is_running("mlx"):
        from superqode.desktop_service.local_models import available

        # MLX serves one model per process. A cached snapshot needs its
        # own server once this one is stopped.
        try:
            active = available("mlx")["models"]
        except (ValueError, OSError):
            active = []
        snapshots = {r["model"]: r for r in rows if r["engine"] == "mlx"}
        rows = [r for r in rows if r["engine"] != "mlx"]
        for identifier in active:
            rows.append(
                {
                    **snapshots.get(identifier, {}),
                    "engine": "mlx",
                    "model": identifier,
                    "loaded": True,
                    "advertised": True,
                }
            )
    if engine in ("", "llama.cpp"):
        rows += gguf_choices(
            {
                "running": manager.is_running("llama.cpp"),
                "installed": manager.is_installed("llama.cpp"),
            }
        )
    installed = {}
    for row in rows:
        name = row["engine"]
        if name not in PRIMARY or engine and engine != name:
            continue
        if model and model not in (row["model"], row.get("name")):
            continue
        if name not in installed:
            installed[name] = manager.is_installed(name)
        guide = recommend(row, hardware, task=task, guardrails=limits)
        ready = bool(row.get("advertised") or installed[name])
        choices.append({**row, "server_installed": ready, "guidance": guide})
    if not choices:
        raise ValueError("No matching installed model. Try sq local models or sq local setup.")
    if model and len(choices) > 1:
        raise ValueError("Several models match. Specify --engine and the exact model ID.")
    choice = min(choices, key=rank)
    guide = choice["guidance"]
    selected = guide["harness"] if harness == "auto" else harness
    if guide["warning"] or selected not in {item["id"] for item in guide["options"]}:
        raise ValueError(guide["warning"] or "Choose a compatible worker for this task")
    engine = choice["engine"]
    if not choice["server_installed"]:
        raise ValueError(f"Install the runtime first with sq local install {engine}")
    return {
        "engine": engine,
        "provider": guide["provider"],
        "model": choice["model"],
        "name": choice.get("name") or choice["model"],
        "harness": selected,
        "reason": NATIVE[selected][1],
        "context": guide["context"],
        "context_source": guide["context_source"],
        "scope": guide["scope"],
        "fit": guide["fit"],
        "task": task,
        "advertised": bool(choice.get("advertised")),
    }


def check_quick_endpoint(provider):
    """Do not inspect one model on loopback and send prompts to another host."""
    from superqode.providers.registry import PROVIDERS

    engine = "llama.cpp" if provider == "llamacpp" else provider
    if engine not in PRIMARY:
        return
    spec = SPECS[engine]
    keys = [PROVIDERS[provider].base_url_env]
    if engine == "ollama":
        keys.append("OLLAMA_API_BASE")
    for key in keys:
        override = os.getenv(key, "") if key else ""
        if override:
            address = urlsplit(override if "://" in override else "http://" + override)
            if (
                address.scheme != "http"
                or address.hostname not in ("localhost", "127.0.0.1")
                or address.port != spec.default_port
                or address.path.rstrip("/") not in ("", "/v1")
                or address.username
                or address.query
                or address.fragment
            ):
                raise ValueError(
                    f"Review {key} before quick start. This setup uses the default local port."
                )


def connect(plan):
    """Start a reviewed local runtime and return the exact advertised model ID."""
    from superqode.desktop_service.local_models import available

    engine, model = plan["engine"], plan["model"]
    if plan["fit"]["rating"] == "Too large":
        raise ValueError("Choose a smaller model. This setup exceeds the estimated memory budget.")
    check_quick_endpoint(plan["provider"])
    spec = SPECS[engine]
    manager = get_manager()
    if not manager.is_running(engine):
        manager.start(
            engine,
            model=model if spec.needs_model else None,
            ctx=plan["context"],
            allow_download=False,
        )
    route = available(engine)
    if engine == "lmstudio" and model in route.get("unloaded_models", []):
        from .lmstudio_api import load

        load(model, plan["context"])
        route = available(engine)
    if model in route["models"]:
        if engine == "ollama":
            from .inventory import check_ollama_placement

            check_ollama_placement(model)
        return model
    if engine == "llama.cpp":
        from pathlib import Path

        if Path(model).name in route["models"]:
            return Path(model).name
    raise ValueError(
        "This server did not advertise the selected model. Check which model is loaded."
    )


def summary(plan):
    return (
        f"{plan['name']} · {plan['engine']} · {NATIVE[plan['harness']][0]}\n"
        f"{plan['reason']}\n"
        f"{plan['fit']['rating']} · {plan['context']:,} tokens ({plan['context_source']}). "
        f"{plan['scope']}"
    )
