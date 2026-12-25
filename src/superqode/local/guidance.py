"""Local, inference-free decisions shared by the desktop, terminal and Factory."""

from __future__ import annotations

from .context_contract import choose_contract, configured_context

NATIVE = {
    "core": ("Core", "Small edits and tests with four tools. Shell commands can use the network."),
    "silicon": ("Silicon", "Focused edits and local code search without a shell."),
    "pipy": ("PiPy", "A compact alternative for editing and terminal commands."),
    "workbench": (
        "Workbench",
        "More tools for larger tasks. Web search and MCP can send data out.",
    ),
    "rlm": ("RLM", "Recursive analysis with Python and child calls. Can take longer."),
}
PRIMARY = ("ollama", "lmstudio", "mlx", "llama.cpp")
TASKS = ("code", "search", "factory")


def positive(value):
    return value if type(value) is int and value > 0 else None


def loaded_window(metadata):
    """Only an actual active instance counts. Maximum model capacity is separate."""
    sizes = [positive(metadata.get("loaded_context"))]
    for instance in metadata.get("loaded_instances") or ():
        if isinstance(instance, dict):
            config = instance.get("config")
            if isinstance(config, dict):
                sizes.append(positive(config.get("context_length")))
    return min(filter(None, sizes), default=None)


def advice(context, *, engine="", task="code", available=None, tools=None, loaded=False):
    """Describe scope without claiming a tool check or certifying a model by name."""
    if task not in TASKS:
        raise ValueError("Choose code, search or factory")
    ids = set(NATIVE if available is None else available)
    # The Factory architect uses its own bounded inspection loop. Its worker
    # must be a write-capable template supported by the Factory compiler.
    if task == "factory":
        ids.intersection_update({"core", "silicon"})
    if engine == "apple-foundation":
        ids.intersection_update({"silicon"})
    short = context < 8192
    if task == "search" or engine == "apple-foundation" or (short and task == "code"):
        order = ("silicon", "core", "pipy")
    else:
        order = ("core", "silicon", "pipy")
    choice = next((key for key in order if key in ids), "")
    scope = (
        "Focus on one file at a time. Start a new thread for a different task."
        if short
        else "Start with a few related files. Use local search to find the rest."
        if context < 32768
        else "Room for a larger change. Search for relevant files before adding a whole folder."
    )
    warning = ""
    if tools is False:
        warning = "Tool use is unavailable. Use chat or switch models before editing."
        choice = ""
    elif not choice:
        warning = "Choose a compatible native harness before starting."
    options = [
        {"id": key, "name": name, "detail": detail}
        for key, (name, detail) in NATIVE.items()
        if key in ids
    ]
    return {
        "harness": choice,
        "reason": NATIVE[choice][1] if choice else warning,
        "context": context,
        "context_source": "loaded limit" if loaded else "estimated limit",
        "scope": scope,
        "warning": warning,
        "options": options,
    }


def recommend(row, hardware, *, task="code", available=None, guardrails=None):
    engine, model = row["engine"], row["model"]
    metadata = row.get("metadata") or {}
    size = positive(metadata.get("size_bytes"))
    gb = row.get("size_gb")
    weights = size / 1024**3 if size else gb if isinstance(gb, (float, int)) and gb > 0 else None
    provider = "llamacpp" if engine == "llama.cpp" else engine
    loaded = loaded_window(metadata)
    saved = configured_context(provider, model)
    limit = min(filter(None, (saved, loaded)), default=None)
    contract = choose_contract(
        row.get("name") or model,
        hardware,
        provider=provider,
        context=limit,
        metadata=metadata,
        weights_gb=weights,
        guardrails=guardrails,
    )
    context = min(contract.context, limit) if limit else contract.context
    return {
        **advice(
            context,
            engine=provider,
            task=task,
            available=available,
            tools=metadata.get("supports_tools"),
            loaded=loaded == context,
        ),
        "fit": contract.fit,
        "provider": provider,
    }


def rank(row):
    """Prefer usable installed models. Keep specialist setups opt-in."""
    rating = row["guidance"]["fit"]["rating"]
    return (
        not row.get("server_installed", True),
        {"Fits": 0, "Tight": 1, "Unknown": 2, "Too large": 3}.get(rating, 2),
        bool(row["guidance"]["warning"]),
        row["engine"] not in PRIMARY,
        not row.get("loaded"),
        not row.get("advertised"),
        row["model"].lower(),
    )
