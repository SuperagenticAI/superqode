"""Built-in SuperQode harness templates."""

from __future__ import annotations

from dataclasses import replace

from .spec import (
    AgentSpec,
    ExecutionPolicySpec,
    HarnessFlavor,
    HarnessSpec,
    ModelPolicySpec,
    RuntimeSpec,
    ChecksSpec,
    SystemOneSpec,
    ToolDiscoverySpec,
)
from .model_routes import model_policy_for_route


def core_template(*, name: str = "core", backend: str = "builtin") -> HarnessSpec:
    """Lean four-tool native coding harness."""
    return HarnessSpec(
        name=name,
        description="Lean native coding harness with read, write, edit, and bash.",
        flavor=HarnessFlavor.CODING,
        runtime=RuntimeSpec(backend=backend),
        model_policy=ModelPolicySpec(
            profile="core",
            config={
                "system_level": "core",
                "tool_profile": "core",
                "max_iterations": 0,
                "session_history_limit": 20,
                "parallel_tools": True,
            },
        ),
        execution_policy=ExecutionPolicySpec(
            sandbox="local",
            approval_profile="balanced",
            allow_read=True,
            allow_write=True,
            allow_shell=True,
            allow_network=False,
        ),
        agents=(
            AgentSpec(
                id="coder",
                role="implementation",
                tools=("read", "write", "edit", "bash"),
            ),
        ),
        checks=ChecksSpec(enabled=False),
        metadata={"template": "core", "builtin_harness": True},
    )


def apple_local_template() -> HarnessSpec:
    """Apple-sized configuration of the existing native execution engine."""
    return HarnessSpec(
        name="apple-local",
        description="Focused on-device development with three file tools and no shell or network.",
        flavor=HarnessFlavor.CODING,
        runtime=RuntimeSpec(backend="builtin"),
        model_policy=ModelPolicySpec(
            primary="apple-foundation/system-on-device",
            profile="apple-local",
            config={
                "system_level": "minimal",
                "tool_profile": "apple-local",
                "max_iterations": 8,
                "session_history_limit": 8,
                "parallel_tools": False,
            },
        ),
        execution_policy=ExecutionPolicySpec(
            sandbox="local",
            approval_profile="balanced",
            allow_read=True,
            allow_write=True,
            allow_shell=False,
            allow_network=False,
        ),
        agents=(
            AgentSpec(
                id="coder",
                role="focused development",
                tools=("read", "write", "edit"),
                system_prompt="Complete one small task. Read relevant files in short line ranges. Use read, write or edit when needed. Keep tool output and answers brief. Report what changed and what remains unverified. Never claim tests passed without their results.",
            ),
        ),
        checks=ChecksSpec(enabled=False),
        metadata={"template": "apple-local", "builtin_harness": True},
    )


def silicon_template() -> HarnessSpec:
    """Small, editable repository coding harness for local models."""
    base = apple_local_template()
    return replace(
        base,
        name="silicon",
        description="Focused local coding with bounded repository search and verification.",
        model_policy=replace(
            base.model_policy,
            profile="silicon",
            config={**base.model_policy.config, "tool_profile": "silicon"},
        ),
        agents=(
            replace(
                base.agents[0],
                tools=("read", "search", "edit", "write"),
                system_prompt=(
                    "Complete one focused repository task. Search for relevant code and read short "
                    "ranges. Make the smallest correct change. Report changes and any checks "
                    "observed. Never claim a check passed without its result."
                ),
            ),
        ),
        metadata={"template": "silicon", "builtin_harness": True},
    )


def coding_template(*, name: str = "superqode-coding", backend: str = "builtin") -> HarnessSpec:
    """Default tool-rich coding harness."""
    return HarnessSpec(
        name=name,
        description="Tool-rich coding harness for repository work.",
        flavor=HarnessFlavor.CODING,
        runtime=RuntimeSpec(backend=backend),
        execution_policy=ExecutionPolicySpec(
            sandbox="local",
            approval_profile="balanced",
            allow_read=True,
            allow_write=True,
            allow_shell=True,
        ),
        agents=(
            AgentSpec(
                id="coder",
                role="implementation",
                tools=(
                    "read_file",
                    "write_file",
                    "list_directory",
                    "edit_file",
                    "insert_text",
                    "patch",
                    "multi_edit",
                    "grep",
                    "glob",
                    "local_code_search",
                    "repo_search",
                    "code_search",
                    "bash",
                    "todo_write",
                    "todo_read",
                ),
            ),
        ),
        checks=ChecksSpec(enabled=True),
        metadata={"template": "coding"},
    )


def workbench_template(*, name: str = "workbench", backend: str = "builtin") -> HarnessSpec:
    """Feature-rich native harness preserving the former default behavior."""
    base = coding_template(name=name, backend=backend)
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": (
                "Best place to start. Web search and MCP are enabled, "
                "with the full native tool set."
            ),
            "model_policy": ModelPolicySpec(
                profile="workbench",
                config={
                    "system_level": "full",
                    "tool_profile": "coding",
                    "max_iterations": 0,
                    "session_history_limit": 20,
                    "parallel_tools": True,
                },
            ),
            "agents": (
                replace(
                    base.agents[0],
                    tools=(*base.agents[0].tools, "web_search", "web_fetch"),
                ),
            ),
            "metadata": {
                "template": "workbench",
                "builtin_harness": True,
                "recommended_start": True,
            },
        }
    )


def systemone_template(*, name: str = "systemone") -> HarnessSpec:
    """Native coding with Jev observing tool gates and deferred discovery."""
    base = workbench_template(name=name)
    from dataclasses import replace

    return replace(
        base,
        description="SystemOne coding harness with progressive tool discovery and Jev decisions.",
        model_policy=replace(
            base.model_policy,
            config={**base.model_policy.config, "deferred_tools": "all"},
        ),
        agents=(replace(base.agents[0], tools=("full",)),),
        systemone=SystemOneSpec(
            enabled=True, client="live", mode="shadow", tool_search_mode="shadow"
        ),
        tool_discovery=ToolDiscoverySpec(
            enabled=True,
            mode="unified",
            search={
                "backend": "bm25",
                "limit": 20,
                "on_error": "fallback",
                "fallback_chain": ["bm25", "lexical"],
            },
            rank={
                "backend": "score",
                "candidate_limit": 8,
                "exact_name_boost": 4.0,
            },
            judge={"backend": "jev", "mode": "shadow"},
            activation={"limit": 3},
            mcp={"mode": "deferred_tools"},
        ),
        metadata={key: value for key, value in base.metadata.items() if key != "recommended_start"}
        | {"template": "systemone", "category": "workflow"},
    )


def no_tool_template(*, name: str = "superqode-no-tool", backend: str = "builtin") -> HarnessSpec:
    """Model-only harness for tool-free reasoning and model evaluation."""
    return HarnessSpec(
        name=name,
        description="Model-only reasoning harness with no tools or repository access.",
        flavor=HarnessFlavor.NO_TOOL,
        runtime=RuntimeSpec(backend=backend),
        execution_policy=ExecutionPolicySpec(
            sandbox="none",
            approval_profile="deny",
            allow_read=False,
            allow_write=False,
            allow_shell=False,
            allow_network=False,
        ),
        agents=(
            AgentSpec(
                id="reasoner",
                role="reasoning",
                tools=(),
            ),
        ),
        metadata={"template": "no-tool"},
    )


def codegem_template(*, name: str = "codegem") -> HarnessSpec:
    """Six-tool native Python harness exclusively for Google's model families."""
    from superqode.codegem.tools import TOOL_NAMES

    return HarnessSpec(
        name=name,
        description="Minimal six-tool Python coding harness for Gemini and Gemma.",
        flavor=HarnessFlavor.CODING,
        runtime=RuntimeSpec(backend="codegem", config={"max_turns": 64, "tool_mode": "auto"}),
        model_policy=ModelPolicySpec(
            profile="codegem", config={"system_level": "core", "tool_profile": "core"}
        ),
        execution_policy=ExecutionPolicySpec(
            sandbox="none",
            approval_profile="none",
            allow_read=True,
            allow_write=True,
            allow_shell=True,
            allow_network=True,
        ),
        agents=(AgentSpec(id="codegem", role="implementation", tools=TOOL_NAMES),),
        checks=ChecksSpec(enabled=False),
        metadata={
            "template": "codegem",
            "builtin_harness": True,
            "pure_permissions": True,
            "rich_stream_events": True,
            "continuity": "exact-resume",
            "session_format": "codegem-jsonl-v1",
            "model_families": ["gemini", "gemma"],
            "selection_warning": "CodeGem tools run with host process permissions, without an OS sandbox or approval prompts.",
        },
    )


def pipy_template(*, name: str = "pipy") -> HarnessSpec:
    """Native Python harness. Runs with the permissions of the process.

    Pi-inspired execution with shared MCP support. The hosting adapter supplies
    contextual policy; tools run without approval prompts or an OS sandbox.
    Selection metadata retains that permission notice for the picker.
    """
    return HarnessSpec(
        name=name,
        description="Pi-inspired Pythonic version",
        flavor=HarnessFlavor.CODING,
        runtime=RuntimeSpec(backend="pipy"),
        model_policy=ModelPolicySpec(
            profile="pipy",
            config={
                # PiPy builds its own prompt and owns its own tools; these keep
                # the surrounding SuperQode plumbing on a sane, minimal setting.
                "system_level": "core",
                "tool_profile": "core",
                "parallel_tools": True,
            },
        ),
        execution_policy=ExecutionPolicySpec(
            sandbox="none",
            approval_profile="none",
            allow_read=True,
            allow_write=True,
            allow_shell=True,
            allow_network=True,
        ),
        agents=(
            AgentSpec(
                id="pipy",
                role="implementation",
                tools=("read", "bash", "edit", "write"),
            ),
        ),
        checks=ChecksSpec(enabled=False),
        metadata={
            "template": "pipy",
            "builtin_harness": True,
            "pure_permissions": True,
            # PiPy emits tool and thinking events, so the streaming path may
            # forward the full runtime vocabulary rather than deltas alone.
            "rich_stream_events": True,
            "continuity": "exact-resume",
            "session_format": "pi-jsonl-v3",
            "selection_warning": (
                "Pure host permissions: PiPy runs tools with the permissions of "
                "the process, with no approval prompts and no sandbox, matching pi."
            ),
        },
    )


def rlm_template(*, name: str = "rlm") -> HarnessSpec:
    """Native recursive coding harness with one persistent Python tool."""
    return HarnessSpec(
        name=name,
        description=(
            "Built-in recursive coding harness: one persistent Python tool, "
            "child agents, and a kernel that runs on the host, in Docker, or "
            "under Pydantic Monty."
        ),
        flavor=HarnessFlavor.CODING,
        runtime=RuntimeSpec(
            backend="rlm",
            config={
                "max_depth": 3,
                "max_children": 8,
                "max_parallel": 4,
                "a2a": {"enabled": False, "hosted_enabled": False, "max_hosted_credits": 0},
                # The resident root worker owns every descendant. Spawning a
                # second worker per child would split the tree-wide limits.
                "resident_root": True,
                "durable_children": False,
                "autonomous_max_rounds": 3,
                "gate_timeout": 120,
                "python_timeout": 120,
                "max_output_chars": 1_000_000,
                "max_checkpoint_bytes": 67_108_864,
            },
        ),
        model_policy=ModelPolicySpec(
            profile="rlm",
            config={
                "system_level": "core",
                "tool_profile": "core",
                "parallel_tools": False,
            },
        ),
        execution_policy=ExecutionPolicySpec(
            sandbox="none",
            approval_profile="none",
            allow_read=True,
            allow_write=True,
            allow_shell=True,
            allow_network=True,
        ),
        agents=(AgentSpec(id="rlm", role="recursive-coding", tools=("python",)),),
        checks=ChecksSpec(enabled=False),
        metadata={
            "template": "rlm",
            "builtin_harness": True,
            "model_tool_count": 1,
            "persistent_python": True,
            "durable_children": True,
            "resident_root": True,
            "global_recursive_tree": True,
            "rich_stream_events": True,
            "continuity": "context-replay",
            "kernel_continuity": "serializable-checkpoint",
            "pure_permissions": True,
            "selection_warning": (
                "Host Python permissions: RLM Python runs with the permissions of "
                "the SuperQode process, with no approval prompts or sandbox."
            ),
        },
    )


def rlm_docker_template(*, name: str = "rlm-docker") -> HarnessSpec:
    """Native RLM with the Python kernel isolated in a container.

    The sandbox profile is only reachable through a HarnessSpec, so shipping
    the two isolation profiles as templates is what makes them selectable
    without hand-authoring YAML.
    """
    base = rlm_template(name=name)
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": (
                "Recursive coding harness with the Python kernel in a Docker "
                "container. Writes are allowed, networking is off."
            ),
            "runtime": RuntimeSpec(
                backend="rlm",
                config={
                    **base.runtime.config,
                    "sandbox": "docker",
                    "sandbox_image": "python:3.12-slim",
                    "allow_network": False,
                    "allow_write": True,
                },
            ),
            "execution_policy": ExecutionPolicySpec(
                sandbox="docker",
                approval_profile="none",
                allow_read=True,
                allow_write=True,
                allow_shell=True,
                allow_network=False,
            ),
            "metadata": {
                **base.metadata,
                "template": "rlm-docker",
                # The host template warns about running as the SuperQode
                # process. That warning is exactly what this profile removes.
                "pure_permissions": False,
                "selection_warning": (
                    "Docker Python: the kernel runs inside a container with "
                    "networking disabled. Requires a running Docker daemon."
                ),
            },
        }
    )


def rlm_hybrid_template(*, name: str = "rlm-hybrid") -> HarnessSpec:
    """Experimental Python+Bash surface over the native RLM core."""
    from dataclasses import replace

    base = rlm_template(name=name)
    return replace(
        base,
        description="Experimental native RLM with persistent Python, explicit Bash jobs and shared history. Host execution; A2A off.",
        runtime=replace(
            base.runtime, config={**base.runtime.config, "tool_surface": "python-bash"}
        ),
        agents=(AgentSpec(id="rlm", role="recursive-coding", tools=("python", "bash")),),
        metadata={
            **base.metadata,
            "template": "rlm-hybrid",
            "experimental": True,
            "model_tool_count": 2,
        },
    )


def rlm_hybrid_docker_template(*, name: str = "rlm-hybrid-docker") -> HarnessSpec:
    from dataclasses import replace

    base = rlm_docker_template(name=name)
    hybrid = rlm_hybrid_template(name=name)
    return replace(
        base,
        description="Experimental Python+Bash RLM inside Docker. Networking off; A2A off.",
        agents=hybrid.agents,
        runtime=replace(
            base.runtime, config={**base.runtime.config, "tool_surface": "python-bash"}
        ),
        metadata={
            **base.metadata,
            "template": "rlm-hybrid-docker",
            "experimental": True,
            "model_tool_count": 2,
        },
    )


def rlm_selective_template(*, name: str = "rlm-selective") -> HarnessSpec:
    from dataclasses import replace

    base = rlm_template(name=name)
    return replace(
        base,
        description="Experimental native RLM with selective stored observations and branch-scoped history. Host execution; A2A off.",
        runtime=replace(base.runtime, config={**base.runtime.config, "observations": "selective"}),
        metadata={**base.metadata, "template": "rlm-selective", "experimental": True},
    )


def rlm_monty_template(*, name: str = "rlm-monty") -> HarnessSpec:
    """Native RLM restricted to read-only analysis under Pydantic Monty."""
    base = rlm_template(name=name)
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": (
                "Recursive analysis harness on Pydantic Monty: persistent "
                "Python, repository reads, and semantic subcalls only."
            ),
            "runtime": RuntimeSpec(
                backend="rlm",
                config={
                    **base.runtime.config,
                    "sandbox": "monty",
                    "allow_network": False,
                    "allow_write": False,
                },
            ),
            "execution_policy": ExecutionPolicySpec(
                sandbox="monty",
                approval_profile="none",
                allow_read=True,
                allow_write=False,
                allow_shell=False,
                allow_network=False,
            ),
            "agents": (AgentSpec(id="rlm", role="recursive-analysis", tools=("python",)),),
            "metadata": {
                **base.metadata,
                "template": "rlm-monty",
                "pure_permissions": False,
                "read_only": True,
                "selection_warning": (
                    "Monty Python: no filesystem, subprocess, network, or "
                    "third-party imports. Writes, shell and rlm.run refuse. "
                    "Needs the 'monty' extra."
                ),
            },
        }
    )


def prime_agent_python_template(*, name: str = "prime-agent-python") -> HarnessSpec:
    """Prime Agent hosted through the native Python RPC client."""
    return HarnessSpec(
        name=name,
        description=("Prime Agent RLM coding loop hosted by prime-agent-python-client over RPC."),
        flavor=HarnessFlavor.CODING,
        runtime=RuntimeSpec(backend="prime-agent"),
        model_policy=ModelPolicySpec(
            profile="prime-agent",
            config={"tool_profile": "core"},
        ),
        execution_policy=ExecutionPolicySpec(
            sandbox="none",
            approval_profile="none",
            allow_read=True,
            allow_write=True,
            allow_shell=True,
            allow_network=True,
        ),
        agents=(
            AgentSpec(
                id="prime-agent",
                role="implementation",
                tools=("read", "write", "edit", "bash"),
            ),
        ),
        checks=ChecksSpec(enabled=False),
        metadata={
            "template": "prime-agent-python",
            "builtin_harness": True,
            "python_client": "prime-agent-python-client",
            "rich_stream_events": True,
            "continuity": "exact-resume",
            "selection_warning": (
                "Prime Agent owns tool execution and runs with the permissions of "
                "the SuperQode process."
            ),
        },
    )


def tau_template(*, name: str = "tau") -> HarnessSpec:
    """Read-only first-party preset for Hugging Face Tau."""
    return HarnessSpec(
        name=name,
        description=(
            "Hugging Face Tau event-first agent in read-only preview mode; "
            "sessions and progress remain visible in SuperQode."
        ),
        flavor=HarnessFlavor.CODING,
        runtime=RuntimeSpec(
            backend="tau",
            config={"tool_mode": "read-only"},
        ),
        model_policy=ModelPolicySpec(
            profile="tau",
            config={
                "tool_profile": "read-only",
                "tau_uses_own_provider_catalog": True,
            },
        ),
        execution_policy=ExecutionPolicySpec(
            sandbox="local",
            approval_profile="deny",
            allow_read=True,
            allow_write=False,
            allow_shell=False,
            allow_network=False,
        ),
        agents=(
            AgentSpec(
                id="tau",
                role="repository-inspection",
                tools=("read",),
            ),
        ),
        checks=ChecksSpec(enabled=False),
        metadata={
            "template": "tau",
            "builtin_harness": True,
            "category": "workflow",
            "continuity": "exact-resume",
            "optional_dependency": "tau-ai>=0.3.3,<0.4",
        },
    )


def rlm_code_template(*, name: str = "rlm-code") -> HarnessSpec:
    """Safe, model-neutral preset for the optional RLM Code backend."""
    return HarnessSpec(
        name=name,
        description=(
            "RLM Code recursive analysis harness with bounded REPL execution, "
            "context isolation, and trajectory evidence."
        ),
        flavor=HarnessFlavor.CODING,
        runtime=RuntimeSpec(
            backend="rlm-code",
            config={
                "rlm_code": {
                    "profile": "lid",
                    "context_profile": "evidence",
                    "sandbox_backend": "docker",
                    "root_observation_mode": "opaque",
                    "history_policy": "offload",
                    "decomposition_hint": True,
                }
            },
        ),
        model_policy=ModelPolicySpec(profile="local-recursive-analysis"),
        execution_policy=ExecutionPolicySpec(
            sandbox="docker",
            approval_profile="deny",
            allow_read=True,
            allow_write=False,
            allow_shell=False,
            allow_network=False,
        ),
        agents=(
            AgentSpec(
                id="rlm-code-root",
                role="recursive repository analysis",
                tools=("python",),
            ),
        ),
        checks=ChecksSpec(enabled=False),
        metadata={
            "template": "rlm-code",
            "builtin_harness": True,
            "category": "workflow",
            "continuity": "fresh-session",
            "optional_dependency": "rlm-code>=0.1.11,<0.2.0",
            "selection_warning": (
                "RLM Code executes generated Python inside its configured sandbox. "
                "Docker is the safe default; unsafe exec is never enabled by this preset."
            ),
        },
    )


def uhp_template(*, name: str = "uhp") -> HarnessSpec:
    """Preset for a harness hosted on a Unified Harness Protocol server.

    The policy fields describe what SuperQode does locally, which is nothing:
    the server owns the tools, the sandbox, and the approvals.
    """
    return HarnessSpec(
        name=name,
        description=(
            "A harness on a Unified Harness Protocol server; the server runs the "
            "agent and SuperQode streams its progress, files, and result."
        ),
        flavor=HarnessFlavor.CODING,
        runtime=RuntimeSpec(backend="uhp"),
        model_policy=ModelPolicySpec(
            profile="uhp",
            config={"uhp_uses_server_model": True},
        ),
        execution_policy=ExecutionPolicySpec(
            sandbox="local",
            approval_profile="deny",
            allow_read=False,
            allow_write=False,
            allow_shell=False,
            allow_network=False,
        ),
        agents=(
            AgentSpec(
                id="uhp",
                role="remote-harness",
                tools=(),
            ),
        ),
        checks=ChecksSpec(enabled=False),
        metadata={
            "template": "uhp",
            "builtin_harness": True,
            "category": "workflow",
            "continuity": "exact-resume",
            "policy_owner": "server",
        },
    )


def deepseek_harness_template(*, name: str = "deepseek-harness") -> HarnessSpec:
    """DeepSeek Harness hosted through its Python SDK over JSON-RPC.

    No Cordis composition is configured on purpose. The SDK injects DeepSeek's
    own bundled default composition whenever none is supplied, so the preset
    stays zero-config and the plugin graph remains upstream's to maintain.
    """
    return HarnessSpec(
        name=name,
        description=(
            "DeepSeek Harness coding agent hosted over JSON-RPC; DeepSeek owns "
            "the loop, tools, and sandbox."
        ),
        flavor=HarnessFlavor.CODING,
        runtime=RuntimeSpec(
            backend="deepseek-harness",
            # workspace-write is the narrower of DeepSeek's two permission
            # modes and is the control the runtime actually enforces.
            config={"deepseek_harness": {"env": {"DSH_PERMISSION_MODE": "workspace-write"}}},
        ),
        model_policy=ModelPolicySpec(
            profile="dsh",
            config={
                "tool_profile": "core",
                "dsh_uses_own_provider_catalog": True,
            },
        ),
        execution_policy=ExecutionPolicySpec(
            sandbox="local",
            approval_profile="none",
            allow_read=True,
            allow_write=True,
            allow_shell=True,
            allow_network=True,
        ),
        agents=(
            AgentSpec(
                id="deepseek",
                role="implementation",
                tools=("read", "write", "edit", "bash"),
            ),
        ),
        checks=ChecksSpec(enabled=False),
        metadata={
            "template": "deepseek-harness",
            "builtin_harness": True,
            "category": "workflow",
            "python_client": "deepseek-harness-sdk",
            "rich_stream_events": True,
            "optional_dependency": "deepseek-harness-sdk",
            "selection_warning": (
                "DeepSeek Harness executes its own tools, so SuperQode approvals "
                "do not gate them. Routes come from DeepSeek's composition, not "
                "SuperQode's model catalog."
            ),
        },
    )


def deepagents_template(*, name: str = "deepagents") -> HarnessSpec:
    """LangChain DeepAgents hosted through its Python SDK.

    DeepAgents brings its own filesystem backend, ``execute`` tool, subagent
    graph, skills, and memory. The preset therefore declares the policy the
    adapter can actually honour rather than one SuperQode would enforce itself.
    """
    return HarnessSpec(
        name=name,
        description=(
            "LangChain DeepAgents coding harness over the DeepAgents SDK; "
            "DeepAgents owns the graph, filesystem backend, and subagents."
        ),
        flavor=HarnessFlavor.CODING,
        runtime=RuntimeSpec(backend="deepagents"),
        model_policy=ModelPolicySpec(
            profile="deepagents",
            config={"tool_profile": "core"},
        ),
        # allow_shell must stay True: the adapter rejects specs without it
        # because DeepAgents exposes `execute` with its filesystem backend.
        execution_policy=ExecutionPolicySpec(
            sandbox="local",
            approval_profile="none",
            allow_read=True,
            allow_write=True,
            allow_shell=True,
            allow_network=True,
        ),
        agents=(
            AgentSpec(
                id="deepagents",
                role="implementation",
                tools=("read", "write", "edit", "bash"),
            ),
        ),
        checks=ChecksSpec(enabled=False),
        metadata={
            "template": "deepagents",
            "builtin_harness": True,
            "category": "workflow",
            "python_client": "deepagents",
            "rich_stream_events": True,
            "optional_dependency": "deepagents>=0.7.0,<0.8.0",
            "selection_warning": (
                "DeepAgents runs its own filesystem and execute tools, so "
                "SuperQode approvals do not gate them. Model routes resolve "
                "through LangChain's provider strings."
            ),
        },
    )


def gemma4_coding_template() -> HarnessSpec:
    """Gemma4-optimized coding harness starting point."""
    base = coding_template(name="gemma4-coding")
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": "Gemma4 local coding harness tuned for strict JSON tool calls.",
            "model_policy": ModelPolicySpec(
                primary="gemma4-local",
                fallbacks=("ds4-local",),
                profile="gemma4-coding",
                temperature=0.2,
                local_hardware="mlx",
                tool_call_format="strict-json",
            ),
            "metadata": {"template": "gemma4-coding"},
        }
    )


def gemma4_no_tool_template() -> HarnessSpec:
    """Gemma4-optimized no-tool harness starting point."""
    base = no_tool_template(name="gemma4-no-tool")
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": "Gemma4 local reasoning harness with no repository tools.",
            "model_policy": ModelPolicySpec(
                primary="gemma4-local",
                fallbacks=("ds4-local",),
                profile="gemma4-no-tool",
                temperature=0.2,
                local_hardware="mlx",
            ),
            "metadata": {"template": "gemma4-no-tool"},
        }
    )


def ds4_coding_template() -> HarnessSpec:
    """DS4/local-fast coding harness starting point."""
    base = coding_template(name="ds4-coding")
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": "DS4 local coding harness tuned for compact JSON tool calls.",
            "model_policy": ModelPolicySpec(
                primary="ds4-local",
                profile="ds4-coding",
                temperature=0.2,
                tool_call_format="compact-json",
            ),
            "metadata": {"template": "ds4-coding"},
        }
    )


def ds4_fast_local_template() -> HarnessSpec:
    """DS4 template for latency-sensitive local coding runs."""
    base = ds4_coding_template()
    return HarnessSpec(
        **{
            **base.__dict__,
            "name": "ds4-fast-local",
            "description": "Compact DS4 coding harness for fast local iteration.",
            "model_policy": ModelPolicySpec(
                primary="ds4-local",
                profile="ds4-fast-local",
                temperature=0.1,
                tool_call_format="compact-json",
                config={
                    "max_iterations": 0,
                    "session_history_limit": 10,
                    "parallel_tools": False,
                    "tool_profile": "ds4",
                },
            ),
            "metadata": {"template": "ds4-fast-local"},
        }
    )


def qwen_coding_template() -> HarnessSpec:
    """Qwen-Coder optimized local coding harness starting point."""
    base = coding_template(name="qwen-coding")
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": "Qwen-Coder local coding harness: low temperature, native tools.",
            "model_policy": ModelPolicySpec(
                primary="ollama/qwen3-coder",
                fallbacks=("ollama/qwen3.5", "glm-4.6"),
                profile="qwen-coding",
                pack="qwen-coder",
                temperature=0.1,
            ),
            "metadata": {"template": "qwen-coding"},
        }
    )


def qwen4_coding_template() -> HarnessSpec:
    """Qwen4-Max coding harness via Alibaba Cloud Model Studio."""
    from .model_routes import model_policy_for_route

    base = coding_template(name="qwen4-coding")
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": (
                "Qwen4-Max 1M-context coding harness via Alibaba Cloud Model Studio "
                "(parallel native tools, adaptive reasoning, explicit prompt cache)."
            ),
            "model_policy": model_policy_for_route("qwen4", profile="qwen4-coding"),
            "metadata": {"template": "qwen4-coding", "model_route": "qwen4"},
        }
    )


def alibaba_token_plan_coding_template() -> HarnessSpec:
    """Interactive coding harness via Alibaba Cloud Model Studio Token Plan."""
    from .model_routes import model_policy_for_route

    base = coding_template(name="alibaba-token-plan-coding")
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": (
                "Interactive Qwen4-Max coding harness via Alibaba Cloud Token Plan "
                "(sk-sp- key, 1M context, Singapore or Beijing region)."
            ),
            "model_policy": model_policy_for_route(
                "alibaba-token-plan", profile="alibaba-token-plan-coding"
            ),
            "metadata": {
                "template": "alibaba-token-plan-coding",
                "model_route": "alibaba-token-plan",
            },
        }
    )


def glm_coding_template() -> HarnessSpec:
    """GLM optimized coding harness starting point."""
    base = coding_template(name="glm-coding")
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": "GLM local/endpoint coding harness: strong agentic coder, native tools.",
            "model_policy": ModelPolicySpec(
                primary="glm-4.6",
                fallbacks=("ollama/qwen3-coder",),
                profile="glm-coding",
                pack="glm",
                temperature=0.2,
            ),
            "metadata": {"template": "glm-coding"},
        }
    )


def glm53_coding_template() -> HarnessSpec:
    """GLM-5.3 / GLM-5.3-Flash harness for Z.AI's first-party general API."""
    from .model_routes import model_policy_for_route

    base = coding_template(name="glm53-coding")
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": (
                "GLM-5.3 long-horizon coding harness via Z.AI's first-party general API "
                "(1M context, preserved thinking, tool streaming, GLM-5.3-Flash fallback)."
            ),
            "model_policy": model_policy_for_route("glm53", profile="glm53-coding"),
            "metadata": {
                "template": "glm53-coding",
                "model_route": "glm53",
                "provider": "zai",
                "api_endpoint": "general",
            },
        }
    )


def glm52_coding_template() -> HarnessSpec:
    """GLM-5.2 harness for Z.AI's first-party general API."""
    base = coding_template(name="glm52-coding")
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": (
                "GLM-5.2 long-horizon coding harness via the first-party Z.AI general API."
            ),
            "model_policy": ModelPolicySpec(
                primary="zai/glm-5.3",
                fallbacks=("zai/glm-5.2", "zai/glm-5.1", "zai/glm-5"),
                profile="glm52-coding",
                pack="glm",
                temperature=0.2,
                context_window=1_000_000,
                reasoning="max",
                config={
                    "parallel_tools": True,
                    "session_history_limit": 30,
                },
            ),
            "metadata": {
                "template": "glm52-coding",
                "provider": "zai",
                "api_endpoint": "general",
            },
        }
    )


def minimax_coding_template() -> HarnessSpec:
    """MiniMax optimized coding harness starting point."""
    base = coding_template(name="minimax-coding")
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": "MiniMax local/endpoint coding harness: long-context reasoning with measured tool behavior.",
            "model_policy": ModelPolicySpec(
                primary="minimax/minimax-m1",
                fallbacks=("ollama/qwen3-coder",),
                profile="minimax-coding",
                pack="minimax",
                temperature=0.2,
                reasoning="medium",
            ),
            "metadata": {"template": "minimax-coding"},
        }
    )


def kimi_k3_coding_template() -> HarnessSpec:
    """Frozen Kimi K3 harness retained for reproducible configurations."""
    base = coding_template(name="kimi-k3-coding")
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": (
                "Kimi K3 long-horizon coding harness with 1M context, max reasoning, "
                "native tools, and cache-friendly extended history."
            ),
            "model_policy": ModelPolicySpec(
                primary="moonshot/kimi-k3",
                fallbacks=("moonshot/kimi-k2.7-code-highspeed", "moonshot/kimi-k2.7-code"),
                profile="kimi-k3-coding",
                context_window=1_048_576,
                reasoning="max",
                config={
                    "parallel_tools": True,
                    "session_history_limit": 40,
                },
            ),
            "metadata": {
                "template": "kimi-k3-coding",
                "provider": "moonshot",
                "api_endpoint": "global",
                "automatic_context_caching": True,
                "deprecated": True,
                "replaced_by": "kimi-coding",
            },
        }
    )


def kimi_coding_template() -> HarnessSpec:
    """Stable Kimi-family coding harness maintained by SuperQode."""
    base = coding_template(name="kimi-coding")
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": (
                "Stable Kimi-family coding harness with long context, max reasoning, "
                "native tools, and cache-friendly extended history."
            ),
            "model_policy": model_policy_for_route("kimi", profile="kimi-coding"),
            "metadata": {
                "template": "kimi-coding",
                "category": "model-family",
                "provider": "moonshot",
                "route": "kimi",
                "channel": "stable",
                "api_endpoint": "global",
                "automatic_context_caching": True,
            },
        }
    )


_BENCHMARK_STANCE = """You are running unattended in a headless benchmark environment.

- There is NO user available. Never ask questions, never request confirmation, and
  never end your turn waiting for input. A response that asks a question scores zero.
- Investigate exhaustively with your tools before concluding anything is missing or
  impossible: inspect history, logs, hidden files, and recoverable state (for example
  `git reflog`, `git fsck --lost-found`, `git stash list`, backup and temp files).
- Always attempt a concrete solution and apply it with your tools. A reasonable
  attempt scores better than a perfect explanation with no changes.
- Before finishing, verify your work by running the relevant commands or tests and
  fix what fails. Finish with a short summary of what you changed."""


def benchmark_coding_template() -> HarnessSpec:
    """Coding harness tuned for unattended benchmark runs (Harbor, Terminal-Bench)."""
    base = coding_template(name="benchmark-coding")
    agents = tuple(
        AgentSpec(**{**agent.__dict__, "system_prompt": _BENCHMARK_STANCE}) for agent in base.agents
    )
    return HarnessSpec(
        **{
            **base.__dict__,
            "description": (
                "Autonomous coding harness for headless benchmark runs: never asks the "
                "user, investigates exhaustively, always attempts and verifies a fix."
            ),
            "agents": agents,
            "execution_policy": ExecutionPolicySpec(
                sandbox="local",
                approval_profile="yolo",
                allow_read=True,
                allow_write=True,
                allow_shell=True,
            ),
            "metadata": {"template": "benchmark-coding", "category": "specialized"},
        }
    )


def strands_template() -> HarnessSpec:
    """Isolated AWS Strands harness with governed read-only defaults."""
    return HarnessSpec(
        name="strands",
        description="AWS Strands harness in an isolated runtime with SuperQode-governed core tools.",
        flavor=HarnessFlavor.CODING,
        runtime=RuntimeSpec(backend="strands", config={"max_turns": 20, "timeout_seconds": 300}),
        execution_policy=ExecutionPolicySpec(allow_read=True, allow_write=False, allow_shell=False),
        agents=(AgentSpec(id="coder", tools=("read", "write", "edit", "bash")),),
        metadata={"template": "strands", "builtin_harness": True, "rich_stream_events": True},
    )


BUILTIN_TEMPLATES = {
    "silicon": silicon_template,
    "strands": strands_template,
    "core": core_template,
    "systemone": systemone_template,
    "workbench": workbench_template,
    "coding": coding_template,
    "benchmark-coding": benchmark_coding_template,
    "benchmark_coding": benchmark_coding_template,
    "no-tool": no_tool_template,
    "no_tool": no_tool_template,
    "pipy": pipy_template,
    "codegem": codegem_template,
    "rlm": rlm_template,
    "rlm-docker": rlm_docker_template,
    "rlm-hybrid": rlm_hybrid_template,
    "rlm-hybrid-docker": rlm_hybrid_docker_template,
    "rlm-selective": rlm_selective_template,
    "rlm_docker": rlm_docker_template,
    "rlm-monty": rlm_monty_template,
    "rlm_monty": rlm_monty_template,
    "prime-agent-python": prime_agent_python_template,
    "tau": tau_template,
    "uhp": uhp_template,
    "deepseek-harness": deepseek_harness_template,
    # Underscore keys stay out of list-templates, matching the other aliases.
    "deepseek_harness": deepseek_harness_template,
    "deepagents": deepagents_template,
    "gemma4-coding": gemma4_coding_template,
    "gemma4-no-tool": gemma4_no_tool_template,
    "gemma4-no_tool": gemma4_no_tool_template,
    "ds4-coding": ds4_coding_template,
    "ds4-fast-local": ds4_fast_local_template,
    "ds4-fast_local": ds4_fast_local_template,
    "qwen-coding": qwen_coding_template,
    "qwen4-coding": qwen4_coding_template,
    "qwen4_coding": qwen4_coding_template,
    "alibaba-token-plan-coding": alibaba_token_plan_coding_template,
    "alibaba_token_plan_coding": alibaba_token_plan_coding_template,
    "glm-coding": glm_coding_template,
    "glm53-coding": glm53_coding_template,
    "glm53_coding": glm53_coding_template,
    "glm52-coding": glm52_coding_template,
    "glm52_coding": glm52_coding_template,
    "minimax-coding": minimax_coding_template,
    "kimi-coding": kimi_coding_template,
    "kimi_coding": kimi_coding_template,
    "kimi-k3-coding": kimi_k3_coding_template,
    "kimi_k3_coding": kimi_k3_coding_template,
}


def get_harness_template(name: str) -> HarnessSpec:
    """Return a built-in harness template by name."""
    normalized = (name or "coding").strip().lower()
    factory = BUILTIN_TEMPLATES.get(normalized)
    if factory is None:
        valid = ", ".join(sorted(BUILTIN_TEMPLATES))
        raise ValueError(f"Unknown harness template {name!r}. Valid templates: {valid}")
    return factory()
