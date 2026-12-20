"""User-facing harness catalogue and name/path resolution."""

from __future__ import annotations

import hashlib
import json
from difflib import get_close_matches
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterable

from ..agent.loop_policy import (
    NativeLoopPolicy,
    core_loop_policy,
    workbench_loop_policy,
)
from .loader import harness_spec_to_dict, load_harness_spec
from .registry import list_registry_specs
from .spec import HarnessSpec
from .templates import (
    BUILTIN_TEMPLATES,
    LEGACY_RLM_TEMPLATES,
    core_template,
    apple_local_template,
    deepagents_template,
    strands_template,
    deepseek_harness_template,
    no_tool_template,
    pipy_template,
    codegem_template,
    rlm_code_template,
    rlm_template,
    tau_template,
    uhp_template,
    workbench_template,
    systemone_template,
)


DEFAULT_HARNESS_ID = "core"


@dataclass(frozen=True)
class HarnessDefinition:
    """One selectable harness entry."""

    id: str
    display_name: str
    description: str
    runtime: str
    source: str
    spec: HarnessSpec
    loop_policy: NativeLoopPolicy
    aliases: tuple[str, ...] = ()
    path: Path | None = None
    available: bool = True
    issue: str = ""
    default: bool = False

    @property
    def tools(self) -> tuple[str, ...]:
        profile = str(self.spec.model_policy.config.get("tool_profile") or "").strip()
        if self.source == "built-in" and self.runtime == "builtin" and profile:
            from ..tools.base import ToolRegistry

            names = tuple(tool.name for tool in ToolRegistry.for_profile(profile).list())
            selected = self.spec.agents[0].tools if self.spec.agents else ()
            if selected and selected != ("full",):
                # The runtime filters the profile by the agent's tool list, so
                # the catalogue must not advertise tools the run will not have.
                allowed = set(selected)
                return tuple(name for name in names if name in allowed)
            return names
        return self.spec.agents[0].tools if self.spec.agents else ()

    @property
    def digest(self) -> str:
        payload = json.dumps(harness_spec_to_dict(self.spec), sort_keys=True, separators=(",", ":"))
        return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @property
    def category(self) -> str:
        """Human-facing catalogue group."""
        explicit = str(self.spec.metadata.get("category") or "").strip()
        if explicit:
            return explicit
        if self.source == "built-in":
            return "workflow"
        if self.source == "built-in-template":
            return "model-preset" if self.spec.model_policy.primary else "workflow"
        return self.source

    @property
    def provider(self) -> str:
        explicit = str(self.spec.metadata.get("provider") or "").strip()
        if explicit:
            return explicit
        primary = str(self.spec.model_policy.primary or "")
        return primary.split("/", 1)[0] if "/" in primary else ""

    @property
    def model(self) -> str:
        primary = str(self.spec.model_policy.primary or "")
        return primary.split("/", 1)[1] if "/" in primary else primary

    @property
    def deprecated(self) -> bool:
        return bool(self.spec.metadata.get("deprecated", False))

    @property
    def catalog_tier(self) -> str:
        """Visibility tier used by curated pickers without affecting resolution."""
        if (
            self.runtime == "rlm"
            and self.id != "rlm"
            and (
                self.source == "built-in-template"
                or (
                    self.spec.metadata.get("customized_from")
                    and self.id.startswith(("rlm-profile-", "rlm-routing-"))
                )
            )
        ):
            return "compatibility"
        if self.category == "model-preset":
            return "compatibility"
        if self.category == "specialized":
            return "specialized"
        if self.source in {"file", "registry"}:
            return "user"
        return "recommended"

    @property
    def recommended(self) -> bool:
        """Whether this entry belongs in the default human-facing picker."""
        return self.catalog_tier in {"recommended", "user"}

    @property
    def continuity(self) -> str:
        """Conservative context continuity available when selecting this harness."""
        explicit = str(self.spec.metadata.get("continuity") or "").strip().lower()
        if explicit in {"exact-resume", "context-replay", "fresh-session"}:
            return explicit
        if self.runtime == "builtin":
            return "context-replay"
        return "fresh-session"

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "display_name": self.display_name,
            "description": self.description,
            "runtime": self.runtime,
            "source": self.source,
            "aliases": list(self.aliases),
            "path": str(self.path) if self.path else None,
            "available": self.available,
            "issue": self.issue,
            "default": self.default,
            "category": self.category,
            "provider": self.provider,
            "model": self.model,
            "deprecated": self.deprecated,
            "catalog_tier": self.catalog_tier,
            "recommended": self.recommended,
            "continuity": self.continuity,
            "tools": list(self.tools),
            "tool_count": len(self.tools),
            "digest": self.digest,
            "recommended_start": bool(self.spec.metadata.get("recommended_start")),
        }


def builtin_harnesses(*, include_legacy_rlm: bool = False) -> tuple[HarnessDefinition, ...]:
    """Return selectable harnesses shipped with SuperQode."""
    core = core_template()
    apple_local = apple_local_template()
    workbench = workbench_template()
    systemone = systemone_template()
    no_tool = no_tool_template(name="no-tool")
    pipy = pipy_template()
    codegem = codegem_template()
    rlm = rlm_template()
    rlm_code = rlm_code_template()
    tau = tau_template()
    uhp = uhp_template()
    dsh = deepseek_harness_template()
    deepagents = deepagents_template()
    from .backends.strands import strands_installation_status

    strands_available, strands_issue = strands_installation_status()
    from .backends.deepagents import deepagents_installation_status
    from .backends.dsh import dsh_installation_status
    from .backends.rlm_code import rlm_code_installation_status
    from .backends.uhp import uhp_backend_status
    from .tau_adapter import tau_installation_status

    tau_available, tau_issue = tau_installation_status()
    uhp_available, uhp_issue = uhp_backend_status()
    dsh_available, dsh_issue = dsh_installation_status()
    deepagents_available, deepagents_issue = deepagents_installation_status()
    rlm_code_available, rlm_code_issue = rlm_code_installation_status()
    workflows = (
        HarnessDefinition(
            id="core",
            display_name="Core",
            description=core.description,
            runtime=core.runtime.backend,
            source="built-in",
            spec=core,
            loop_policy=core_loop_policy(),
            aliases=("minimal",),
            default=True,
        ),
        HarnessDefinition(
            id="rlm",
            display_name="RLM",
            description=rlm.description,
            runtime=rlm.runtime.backend,
            source="built-in",
            spec=rlm,
            loop_policy=core_loop_policy(),
            aliases=("rlm-native",),
        ),
        HarnessDefinition(
            id="pipy",
            display_name="PiPy",
            description=pipy.description,
            runtime=pipy.runtime.backend,
            source="built-in",
            spec=pipy,
            loop_policy=core_loop_policy(),
            aliases=("pi", "pi-python"),
        ),
        HarnessDefinition(
            id="workbench",
            display_name="Workbench",
            description=workbench.description,
            runtime=workbench.runtime.backend,
            source="built-in",
            spec=workbench,
            loop_policy=workbench_loop_policy(),
            aliases=("coding", "native", "build"),
        ),
        HarnessDefinition(
            id="codegem",
            display_name="CodeGem",
            description=codegem.description,
            runtime="codegem",
            source="built-in",
            spec=codegem,
            loop_policy=core_loop_policy(),
            aliases=("code-gem",),
        ),
        HarnessDefinition(
            id="systemone",
            display_name="SystemOne",
            description=systemone.description,
            runtime=systemone.runtime.backend,
            source="built-in",
            spec=systemone,
            loop_policy=workbench_loop_policy(),
            aliases=("systemone-coding",),
        ),
        HarnessDefinition(
            id="no-tool",
            display_name="No Tool",
            description=no_tool.description,
            runtime=no_tool.runtime.backend,
            source="built-in",
            spec=no_tool,
            loop_policy=core_loop_policy(),
            aliases=("no_tool",),
        ),
        HarnessDefinition(
            id="apple-local",
            display_name="Apple on-device",
            description=apple_local.description,
            runtime="builtin",
            source="built-in",
            spec=apple_local,
            loop_policy=core_loop_policy(),
        ),
    )
    reserved = {entry.id for entry in workflows}
    reserved.update(alias for entry in workflows for alias in entry.aliases)
    reserved.add("tau")
    reserved.add("rlm-code")
    reserved.add("uhp")
    reserved.add("deepseek-harness")
    reserved.add("deepagents")
    reserved.add("strands")
    presets: list[HarnessDefinition] = []
    seen_factories: set[object] = set()
    templates = BUILTIN_TEMPLATES
    if include_legacy_rlm:
        templates = {**templates, **LEGACY_RLM_TEMPLATES}
    for template_id, factory in templates.items():
        if "_" in template_id or template_id in reserved or factory in seen_factories:
            continue
        seen_factories.add(factory)
        spec = factory()
        presets.append(
            HarnessDefinition(
                id=template_id,
                display_name="Silicon Harness" if template_id == "silicon" else template_id,
                description=spec.description,
                runtime=spec.runtime.backend,
                source="built-in-template",
                spec=spec,
                loop_policy=(
                    core_loop_policy()
                    if spec.flavor.value == "no_tool" or template_id == "silicon"
                    else workbench_loop_policy()
                ),
                aliases=(template_id.replace("-", "_"),),
            )
        )
    tau_entry = HarnessDefinition(
        id="tau",
        display_name="Tau (Hugging Face)",
        description=tau.description,
        runtime=tau.runtime.backend,
        source="optional:tau",
        spec=tau,
        loop_policy=workbench_loop_policy(),
        aliases=("huggingface-tau", "hf-tau"),
        available=tau_available,
        issue=tau_issue,
    )
    rlm_code_entry = HarnessDefinition(
        id="rlm-code",
        display_name="RLM Code",
        description=rlm_code.description,
        runtime=rlm_code.runtime.backend,
        source="optional:rlm-code",
        spec=rlm_code,
        loop_policy=workbench_loop_policy(),
        aliases=("rlm_code", "recursive-language-model-code"),
        available=rlm_code_available,
        issue=rlm_code_issue,
    )
    uhp_entry = HarnessDefinition(
        id="uhp",
        display_name="UHP harness",
        description=uhp.description,
        runtime=uhp.runtime.backend,
        source="optional:uhp",
        spec=uhp,
        loop_policy=workbench_loop_policy(),
        aliases=("unified-harness-protocol", "harness-router"),
        available=uhp_available,
        issue=uhp_issue,
    )
    dsh_entry = HarnessDefinition(
        id="deepseek-harness",
        display_name="DeepSeek Harness",
        description=dsh.description,
        runtime=dsh.runtime.backend,
        source="optional:deepseek-harness",
        spec=dsh,
        loop_policy=workbench_loop_policy(),
        aliases=("dsh", "deepseek", "deepseek_harness"),
        available=dsh_available,
        issue=dsh_issue,
    )
    deepagents_entry = HarnessDefinition(
        id="deepagents",
        display_name="DeepAgents",
        description=deepagents.description,
        runtime=deepagents.runtime.backend,
        source="optional:deepagents",
        spec=deepagents,
        loop_policy=workbench_loop_policy(),
        aliases=("deep-agents", "langchain-deepagents"),
        available=deepagents_available,
        issue=deepagents_issue,
    )
    strands_entry = HarnessDefinition(
        id="strands",
        display_name="Strands",
        description=strands_template().description,
        runtime="strands",
        source="optional:strands",
        spec=strands_template(),
        loop_policy=core_loop_policy(),
        aliases=("aws-strands",),
        available=strands_available,
        issue=strands_issue,
    )
    # Keep optional first-party harness integrations on the first picker page.
    # They remain visible with a setup hint when their dependency is missing.
    return (
        workflows
        + (rlm_code_entry, tau_entry, uhp_entry, dsh_entry, deepagents_entry, strands_entry)
        + tuple(presets)
    )


def _candidate_paths(root: Path) -> Iterable[Path]:
    seen: set[Path] = set()
    direct = (root / "harness.yaml", root / "harness.yml", root / "harness.json")
    directories = (root / ".superqode" / "harnesses", Path.home() / ".superqode" / "harnesses")
    for path in direct:
        if path.is_file() and path.resolve() not in seen:
            seen.add(path.resolve())
            yield path
    for directory in directories:
        if not directory.is_dir():
            continue
        for pattern in ("*.yaml", "*.yml", "*.json"):
            for path in sorted(directory.glob(pattern)):
                resolved = path.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    yield path
    for item in list_registry_specs():
        raw = item.get("spec")
        if raw:
            path = Path(str(raw)).expanduser()
            if path.is_file() and path.resolve() not in seen:
                seen.add(path.resolve())
                yield path


def list_harnesses(root: str | Path = ".") -> list[HarnessDefinition]:
    """List built-in and discoverable HarnessSpec entries."""
    return _catalog(root, include_legacy_rlm=False)


def _catalog(root, *, include_legacy_rlm):
    entries = list(builtin_harnesses(include_legacy_rlm=include_legacy_rlm))
    defaults = Path(root).expanduser().resolve() / ".superqode" / "rlm.yaml"
    if defaults.exists() or defaults.is_symlink():
        from superqode.rlm.settings import configured

        for index, entry in enumerate(entries):
            if entry.id == "rlm":
                try:
                    if defaults.is_symlink() or not defaults.resolve().is_relative_to(
                        Path(root).expanduser().resolve()
                    ):
                        raise ValueError("Refusing linked RLM settings outside project defaults")
                    saved = load_harness_spec(defaults)
                    if saved.name != "rlm" or saved.runtime.backend != "rlm":
                        raise ValueError("Invalid native RLM defaults")
                    spec = configured(saved, saved.runtime.config)
                    entries[index] = replace(
                        entry, spec=spec, description=spec.description, path=defaults
                    )
                except Exception as exc:
                    entries[index] = replace(
                        entry, available=False, issue=f"Invalid RLM settings: {exc}"
                    )
    known = {entry.id for entry in entries} | set(LEGACY_RLM_TEMPLATES)
    for path in _candidate_paths(Path(root).expanduser().resolve()):
        try:
            spec = load_harness_spec(path)
            entry_id = spec.name.strip().lower()
            if not entry_id or entry_id in known:
                continue
            known.add(entry_id)
            entries.append(
                HarnessDefinition(
                    id=entry_id,
                    display_name=spec.name,
                    description=spec.description,
                    runtime=spec.runtime.backend,
                    source="registry" if "harness-registry" in str(path) else "file",
                    spec=spec,
                    loop_policy=workbench_loop_policy(),
                    path=path.resolve(),
                )
            )
        except Exception:
            # Listing should remain useful when one unrelated spec is broken.
            continue
    if include_legacy_rlm:
        return entries
    return [
        entry
        for entry in entries
        if not (entry.runtime == "rlm" and entry.catalog_tier == "compatibility")
    ]


def recommended_harnesses(root: str | Path = ".") -> list[HarnessDefinition]:
    """Return the curated default view while keeping the full catalog resolvable."""
    return [entry for entry in list_harnesses(root) if entry.recommended]


def optional_harnesses(root: str | Path = ".") -> list[HarnessDefinition]:
    """Return external harness integrations that are neither profiles nor ACP agents."""
    return [entry for entry in list_harnesses(root) if entry.source.startswith("optional:")]


def resolve_harness(
    reference: str | Path | None = None, *, root: str | Path = "."
) -> HarnessDefinition:
    """Resolve a built-in/discovered harness name or an explicit spec path."""
    raw = str(reference or DEFAULT_HARNESS_ID).strip()
    candidate = Path(raw).expanduser()
    if candidate.is_file():
        spec = load_harness_spec(candidate)
        return HarnessDefinition(
            id=spec.name.strip().lower(),
            display_name=spec.name,
            description=spec.description,
            runtime=spec.runtime.backend,
            source="file",
            spec=spec,
            loop_policy=workbench_loop_policy(),
            path=candidate.resolve(),
        )

    normalized = raw.lower()
    for entry in _catalog(root, include_legacy_rlm=True):
        if normalized == entry.id or normalized in entry.aliases:
            if entry.id == "rlm" and not entry.available:
                raise ValueError(entry.issue)
            return entry
    entries = list_harnesses(root)
    available = ", ".join(entry.id for entry in entries)
    names = [name for entry in entries for name in (entry.id, *entry.aliases)]
    matches = get_close_matches(normalized, names, n=3, cutoff=0.55)
    suggestion = f" Did you mean {', '.join(repr(item) for item in matches)}?" if matches else ""
    raise ValueError(f"Unknown harness {raw!r}.{suggestion} Available harnesses: {available}")


__all__ = [
    "DEFAULT_HARNESS_ID",
    "HarnessDefinition",
    "builtin_harnesses",
    "list_harnesses",
    "optional_harnesses",
    "recommended_harnesses",
    "resolve_harness",
]
