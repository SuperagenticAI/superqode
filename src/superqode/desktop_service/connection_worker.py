"""Run vendor-owned subscriptions and remote protocols without inventing a model route."""

from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import uuid


APPROVAL_LOCK = threading.Lock()


def approval(emit, name, arguments):
    with APPROVAL_LOCK:
        identity = uuid.uuid4().hex
        emit("approval", {"request_id": identity, "tool": {"name": name, "arguments": arguments}})
        from .controls import _router

        if _router is None:
            raise RuntimeError("Runtime control channel is unavailable")
        return _router.decision(identity).get("allow") is True


async def run_connection(request, directory, emit, secrets):
    from .conversations import with_handoff

    route = request["_desktop_connection"]
    kind = route["kind"]
    config = json.loads(os.environ.pop("SUPERQODE_DESKTOP_REMOTE", "{}"))
    if kind in {"a2a", "uhp"}:
        from .remote_worker import run_remote

        return await run_remote(with_handoff(request), route, config, emit, secrets)
    vendor = route.get("subscription_vendor")
    if vendor:
        from superqode.providers.subscription_env import subscription_child_env

        _, removed = subscription_child_env(vendor)
        for name in removed:
            os.environ.pop(name, None)
        emit(
            "billing",
            {
                "requested": "subscription",
                "ignored_api_key_variables": removed,
                "verified": False,
                "owner": vendor,
            },
        )
    from superqode.agent.loop import AgentConfig
    from superqode.runtime.registry import create_runtime
    from superqode.tools.base import ToolRegistry
    from superqode.providers.gateway.litellm_gateway import LiteLLMGateway

    runtime_kwargs = {}
    if route["runtime"] == "antigravity-cli":
        # Desktop workers execute one turn per process, so one-shot stream-json
        # avoids extra stdin teardown while still streaming structured events
        # and preserving conversation continuity via session_id/resume_thread.
        runtime_kwargs["persistent"] = False
    runtime = create_runtime(
        route["runtime"],
        config=AgentConfig(
            provider="agent",
            model=request.get("model") or "",
            working_directory=Path(request["cwd"]),
            session_storage_dir=str(Path(request["state_root"]) / "vendor-sessions"),
        ),
        tools=ToolRegistry.for_profile("coding"),
        gateway=LiteLLMGateway(),
        approval_callback=lambda name, args: approval(emit, name, args),
        billing_requested="subscription"
        if vendor
        else "byok"
        if route.get("auth") == "byok"
        else "agent-managed",
        **runtime_kwargs,
    )
    from .controls import inbox

    inbox(emit).bind(runtime)
    try:
        from .connection_controls import apply_runtime_controls

        plan = apply_runtime_controls(runtime, route, request.get("acp_options") or {})
        if request.get("session_id"):
            import inspect

            resume_kwargs = {}
            if (request.get("_continuity") or {}).get("use_configured_model"):
                sig = inspect.signature(runtime.resume_thread)
                if "use_configured_model" in sig.parameters:
                    resume_kwargs["use_configured_model"] = True
            resume = runtime.resume_thread(request["session_id"], **resume_kwargs)
            if inspect.isawaitable(resume):
                await resume
        if plan:
            await runtime.set_plan_mode(plan == "on")
        prompt = request["prompt"]
        if route["runtime"] == "codex-cli":
            parts = prompt.strip().split(maxsplit=1)
            arguments = parts[1] if len(parts) == 2 else ""
            if parts[:1] == ["/plan"]:
                if not arguments:
                    raise ValueError(
                        "Enter /plan followed by a task, or enable Codex Plan mode in Agent Controls."
                    )
                await runtime.set_plan_mode(True)
                prompt = arguments
            elif parts[:1] == ["/review"]:
                from superqode.codex_commands import review_arguments

                if request.get("context_snapshot") or request.get("image_snapshots"):
                    raise ValueError(
                        "Codex review takes a Git target or instructions. Send attachments in a regular Codex turn."
                    )
                instructions, base, commit, detached = review_arguments(arguments)
                runtime.set_review(instructions, base=base, commit=commit, detached=detached)
        prompt = with_handoff({**request, "prompt": prompt})["prompt"]
        if hasattr(runtime, "run_harness_events"):
            import inspect as _inspect

            terminal_result = False
            image_kwargs = {}
            if request.get("image_snapshots"):
                from .images import load_snapshots

                sig = _inspect.signature(runtime.run_harness_events)
                if "images" in sig.parameters:
                    image_kwargs["images"] = load_snapshots(request)
            async for event in runtime.run_harness_events(prompt, **image_kwargs):
                emit("harness_event", {"event": event.type, "payload": dict(event.data)})
                if (
                    event.type in {"error", "run.failed"}
                    or (
                        event.type == "model_result"
                        and (
                            event.data.get("error")
                            or event.data.get("stopped_reason") in {"error", "cancelled"}
                        )
                    )
                    or (
                        event.type == "turn_complete"
                        and event.data.get("status")
                        in {"error", "failed", "cancelled", "interrupted"}
                    )
                ):
                    raise RuntimeError(
                        str(event.data.get("error") or "Vendor agent did not complete")
                    )
                if event.type == "model_result" or (
                    event.type == "turn_complete" and event.data.get("status") == "completed"
                ):
                    terminal_result = True
            if not terminal_result:
                raise RuntimeError("Vendor agent stream ended without a successful terminal result")
        else:
            response = await runtime.run(prompt)
            if response.stopped_reason in {"error", "cancelled"}:
                raise RuntimeError(response.error or response.content or "Agent did not complete")
            from .conversations import tool_protocol_leak

            if response.content and not tool_protocol_leak(response.content):
                emit("answer", {"text": response.content})
        session_id = getattr(runtime, "thread_id", None) or getattr(runtime, "session_id", None)
        emit(
            "result",
            {
                "status": "completed",
                "route": route["id"],
                "native_continuity": False,
                "vendor_continuity": bool(session_id and hasattr(runtime, "resume_thread")),
                "session_id": session_id,
                "harness_digest": route["digest"],
            },
        )
    finally:
        if hasattr(runtime, "aclose"):
            await runtime.aclose()
