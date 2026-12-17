"""Resolve and pin executable OFS plans without importing the coding engine."""

from copy import deepcopy
import hashlib
import json
import platform

from .hooks import SUPPORTED_HOOK_FORMATS, effective_hooks
from .resolution import resolve
from .validation import validate


def canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


def digest(value):
    return "sha256:" + hashlib.sha256(canonical(value).encode()).hexdigest()


def prepare(
    root,
    *,
    model=None,
    judge_model=None,
    allow_write=False,
    max_effects=100,
    timeout=120,
    automation=None,
    worker_overrides=None,
):
    report = validate(root)
    if not report.valid:
        raise ValueError("Invalid OFS tree; run the validator for diagnostics")
    if (
        not isinstance(max_effects, int)
        or isinstance(max_effects, bool)
        or not 1 <= max_effects <= 1000
    ):
        raise ValueError("max_effects must be between 1 and 1000")
    if not isinstance(timeout, int) or isinstance(timeout, bool) or not 1 <= timeout <= 3600:
        raise ValueError("timeout must be between 1 and 3600 seconds")
    tree = report.tree
    resolved = resolve(tree)
    blockers = []
    factory = deepcopy(tree.factory)
    if model:
        for worker in resolved["workers"].values():
            worker.pop("harness", None)
            worker["model"] = model
    if judge_model:
        for scorer in resolved["scorers"].values():
            scorer["model"] = judge_model
    for override in worker_overrides or []:
        worker = override["worker"]
        if worker not in resolved["workers"]:
            raise ValueError("Worker override must reference a declared worker")
        from .resolution import overlay

        resolved["workers"][worker] = overlay(
            resolved["workers"][worker],
            {key: value for key, value in override.items() if key != "worker"},
        )
    entry = None
    if automation is not None:
        if automation not in resolved["automations"]:
            raise ValueError("Unknown OFS automation")
        settings = resolved["automations"][automation]
        if settings.get("enabled", True) is not True:
            raise ValueError("Automation is disabled")
        if "stage" in settings:
            entry = settings["stage"]
        else:
            target = settings["worker"]
            resolved["workers"][target] = deepcopy(settings)
            if model:
                resolved["workers"][target].pop("harness", None)
                resolved["workers"][target]["model"] = model
            resolved["foreman"] = target
            factory.pop("blueprint", None)

    def block(code):
        if code not in blockers:
            blockers.append(code)

    if factory.get("cloudProviders"):
        block("cloud_identity_adapter_required")
    if automation is not None:
        from .schedules import slot

        for trigger in resolved["automations"][automation]["triggers"]:
            if "schedule" in trigger:
                try:
                    slot(trigger["schedule"]["cron"], 0)
                except ValueError:
                    block("schedule_expression_unsupported")
    if len(factory["repositories"]) > 1:
        block("multi_repository_adapter_required")
    # OFS 0.2.0 hooks are never dropped silently: unsupported enforcement blocks the plan.
    if any(
        source.get("format") not in SUPPORTED_HOOK_FORMATS
        for sources in effective_hooks(tree).values()
        for source in sources
        if isinstance(source, dict)
    ):
        block("hooks_enforcement_adapter_required")
    if "blueprint" not in factory and automation is None and len(resolved["workers"]) > 1:
        block("dynamic_spawning_adapter_required")
    for worker in resolved["workers"].values():
        harness = worker.get("harness", {})
        if harness and harness.get("type") not in {"superqode", "builtin"}:
            block("harness_adapter_required")
        reference = harness.get("model") if harness else worker.get("model")
        if (
            not isinstance(reference, str)
            or "/" not in reference
            or not all(reference.split("/", 1))
        ):
            block("explicit_provider_model_required")
        if harness.get("auth") is not None:
            block("harness_auth_adapter_required")
        if harness.get("reasoningLevel") is not None and not isinstance(
            harness["reasoningLevel"], str
        ):
            block("invalid_reasoning_level")
        if worker.get("secrets"):
            block("worker_secret_exposure_adapter_required")
        if worker.get("mcpServers"):
            block("mcp_adapter_required")
        if worker.get("networkPolicy") not in (None, {}):
            block("host_egress_adapter_required")
        runner = worker.get("runner")
        if runner:
            runner_data = tree.group("runner")[runner].data
            host_os = {"Darwin": "macos", "Linux": "linux", "Windows": "windows"}.get(
                platform.system()
            )
            target = runner_data.get("platform", {})
            if target.get("os", "linux") != host_os:
                block("runner_os_mismatch")
            arch = {"arm64": "aarch64", "AMD64": "x86_64"}.get(
                platform.machine(), platform.machine()
            )
            if target.get("arch", arch) != arch:
                block("runner_arch_mismatch")
            if target.get("linux"):
                block("container_runner_adapter_required")
            if target.get("mac", {}).get("version"):
                block("runner_os_version_adapter_required")
            if runner_data.get("setupCommands"):
                block("runner_setup_adapter_required")
            if runner_data.get("instanceShape") or runner_data.get("capabilities", {}).get(
                "computerUse"
            ):
                block("runner_capability_adapter_required")
    for scorer in resolved["scorers"].values():
        if scorer.get("samplingRate", 100) == 0:
            continue
        if not isinstance(scorer.get("model"), str) or "/" not in scorer["model"]:
            block("explicit_scorer_provider_model_required")
        if scorer.get("runner"):
            block("scorer_runner_adapter_required")
        if (
            scorer.get("secrets")
            or scorer.get("mcpServers")
            or scorer.get("networkPolicy") not in (None, {})
        ):
            block("scorer_environment_adapter_required")

    def prompts(node):
        for stage in node["stages"].values():
            stage["_ofs_gate_order"] = list(stage.get("gates", {}))
            if isinstance(stage.get("prompt"), dict):
                stage["prompt"] = tree.files[stage["prompt"]["file"]].decode("utf-8")
            if "stages" in stage:
                prompts(stage)

    if "blueprint" in factory:
        prompts(factory["blueprint"])
    payload = {
        "format": "superqode.ofs-plan/1",
        "source_digest": tree.digest,
        "factory": factory,
        "resolved": resolved,
        "entry_stage": entry,
        "automation": automation,
        "automation_prompt": resolved["automations"][automation]["prompt"] if automation else None,
        "profile": {
            "allow_write": bool(allow_write),
            "max_effects": max_effects,
            "timeout": timeout,
        },
        "blockers": blockers,
    }
    return {**payload, "digest": digest(payload)}


def summary(plan):
    return {
        key: plan[key] for key in ("format", "digest", "source_digest", "profile", "blockers")
    } | {
        "execution_supported": not plan["blockers"],
        "execution_started": False,
        "delivery_authorized": False,
        "model_connection_verified": False,
        "worker_count": len(plan["resolved"]["workers"]),
    }
