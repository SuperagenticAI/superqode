"""Shared native RLM configuration for terminal, CLI and desktop callers."""

from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import hashlib
import os
import tempfile

from superqode.harness.loader import save_harness_spec


def configured(spec, config):
    config = deepcopy(config)
    if config.get("sandbox") == "docker" and "allow_network" not in config:
        config["allow_network"] = False
    if config.get("sandbox") == "monty":
        config.update(allow_write=False, allow_shell=False, allow_network=False)
    from superqode.rlm.delegation_policy import DelegationPolicy
    from superqode.rlm.budget import BudgetPolicy
    from superqode.rlm.profile import RLMProfile
    from superqode.rlm.sandbox import RLMSandboxConfig

    if spec is None or spec.runtime.backend != "rlm":
        raise ValueError("Select a native RLM harness before configuring its profile")
    selected = RLMProfile.from_config(config)
    sandbox = RLMSandboxConfig.from_config(config, execution_policy=spec.execution_policy)
    selected.validate_sandbox(sandbox)
    BudgetPolicy.from_config(config.get("budget"))
    DelegationPolicy.from_config(config.get("a2a"))
    name = "rlm"
    return replace(
        spec,
        name=name,
        description=f"Native RLM: {selected.tool_surface}, {selected.observations} observations.",
        runtime=replace(spec.runtime, config=deepcopy(config)),
        execution_policy=replace(
            spec.execution_policy,
            sandbox=sandbox.backend,
            allow_read=sandbox.policy.allow_read,
            allow_write=sandbox.policy.allow_write,
            allow_shell=sandbox.policy.allow_shell,
            allow_network=sandbox.allow_network,
        ),
        agents=tuple(replace(agent, tools=selected.tools) for agent in spec.agents),
        metadata={
            **deepcopy(spec.metadata),
            "customized_from": "rlm",
            "read_only": not sandbox.policy.allow_write or sandbox.backend == "monty",
            "model_tool_count": len(selected.tools),
            "pure_permissions": not sandbox.isolated,
            "selection_warning": "Host execution uses process permissions."
            if not sandbox.isolated
            else f"{sandbox.backend} execution boundary; networking {'on' if sandbox.allow_network else 'off'}.",
            "experimental": selected.tool_surface != "python"
            or selected.observations != "transcript",
        },
    )


def save_settings(spec, root: Path, *, snapshot=False):
    """Atomically save defaults or a content-addressed launch outside harness discovery."""
    root = Path(root).resolve()
    directory = root / ".superqode"
    if snapshot:
        directory /= "rlm-snapshots"
    if not directory.resolve().is_relative_to(root):
        raise ValueError("RLM settings directory is outside the project")
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=directory, suffix=".yaml", delete=False) as stream:
        temp = Path(stream.name)
    try:
        save_harness_spec(spec, temp)
        name = hashlib.sha256(temp.read_bytes()).hexdigest() if snapshot else "rlm"
        target = directory / (name + ".yaml")
        if target.is_symlink():
            raise ValueError("Refusing to replace linked RLM settings")
        os.replace(temp, target)
        return target
    finally:
        temp.unlink(missing_ok=True)
