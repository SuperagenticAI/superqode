"""Save RLM settings without changing running workers."""

from superqode.rlm.settings import configured, save_settings


def save_routing_profile(spec, config, root, *, snapshot=False):
    if spec is None or spec.runtime.backend != "rlm":
        raise ValueError("Select a native RLM harness before configuring A2A.")
    return save_runtime_profile(
        spec, {**spec.runtime.config, "a2a": config}, root, snapshot=snapshot
    )


def save_runtime_profile(spec, config, root, *, snapshot=False):
    return save_settings(configured(spec, config), root, snapshot=snapshot)
