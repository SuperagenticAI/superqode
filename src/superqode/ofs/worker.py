"""One subprocess-owned harness effect. Imported only by explicit OFS execution."""

import asyncio
import contextlib
from dataclasses import replace
import json
import os
from pathlib import Path
import signal
import sys
import threading
import time


async def execute(request):
    from superqode.harness import (
        AgentSpec,
        ContextSpec,
        ExecutionPolicySpec,
        FileHarnessStore,
        ModelPolicySpec,
        RuntimeSpec,
        get_harness_template,
        init_harness,
    )
    from superqode.factory.protection import worker_scope
    from superqode.governance import governance_scope, load_governance

    settings = request["settings"]
    harness = settings.get("harness", {})
    reference = harness.get("model") if harness else settings["model"]
    provider, model = reference.split("/", 1)
    working = Path(request["workspace"]).resolve()
    sessions = Path(request["sessions"]).resolve()
    coding = request["operation"] == "stage" and request["repository"]
    write = coding and request["allow_write"]
    instructions = settings.get("instructions", "")
    instructions += "\n\n" + "\n\n".join(
        f"## Skill: {name}\n{body}" for name, body in settings.get("skills", {}).items()
    )
    spec = replace(
        get_harness_template("core" if coding else "no-tool"),
        name="ofs-" + request["worker"],
        runtime=RuntimeSpec(backend="builtin", config={"mcp_config": False}),
        context=ContextSpec(
            instruction_files=(),
            skills_dir="",
            roles_dir="",
            session_storage=str(sessions / "conversations"),
            prompt_persistence="full",
        ),
        model_policy=ModelPolicySpec(
            primary=reference,
            profile="core" if coding else None,
            reasoning=harness.get("reasoningLevel"),
            config={
                "max_iterations": 8,
                "session_history_limit": 1000,
                "parallel_tools": False,
                **({"tool_profile": "core", "system_level": "core"} if coding else {}),
            },
        ),
        execution_policy=ExecutionPolicySpec(
            allow_read=coding,
            allow_write=write,
            allow_shell=False,
            allow_network=False,
            approval_profile="allow" if write else "deny",
        ),
        agents=(
            AgentSpec(
                id=request["worker"],
                system_prompt=instructions,
                tools=("read", "write", "edit") if write else ("read",) if coding else (),
                max_iterations=8,
            ),
        ),
    )
    store = FileHarnessStore(sessions / "ledger")
    kernel = await init_harness(spec, store=store)
    session = await kernel.session(request["session"])
    governance = load_governance(working, harness_spec=spec, secure_defaults=True)
    with governance_scope(governance), worker_scope(working, sessions, allow_network=False):
        result = await session.prompt(
            request["prompt"],
            provider=provider,
            model=model,
            working_directory=working,
            metadata={"agent_max_tokens": 4096},
        )
    if result.response.error or result.response.stopped_reason != "complete":
        raise RuntimeError("OFS harness effect did not complete")
    return {
        "content": result.content,
        "tokens": result.total_tokens,
        "cost_usd": result.cost_usd,
        "tool_calls": result.tool_calls_made,
        "session": result.session_id,
        "harness_run": result.run_id,
    }


def main():
    owner = os.getppid()

    def watch_owner():
        while True:
            time.sleep(0.5)
            if os.getppid() != owner:
                os.kill(os.getpid(), signal.SIGKILL)

    threading.Thread(target=watch_owner, daemon=True).start()
    request = json.loads(sys.stdin.buffer.read(2_000_001))
    with contextlib.redirect_stdout(sys.stderr):
        result = asyncio.run(execute(request))
    sys.stdout.write(json.dumps(result))


if __name__ == "__main__":
    main()
