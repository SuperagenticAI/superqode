"""Native CodeGem lifecycle, sharing PiPy's durable loop and protocol events."""

from __future__ import annotations

import json
from .execution_contract import execution_contract

from dataclasses import replace
from pathlib import Path

from .pipy_adapter import PiPyHarnessProtocolAdapter, translate_event
from .protocol import HarnessCreateRequest, HarnessDescriptor, HarnessSessionRef
from .events import HarnessEvent


class CodeGemHarnessProtocolAdapter(PiPyHarnessProtocolAdapter):
    def __init__(self, *, session_factory=None):
        super().__init__(session_factory=session_factory)
        self._streams: dict[str, object] = {}
        from superqode.codegem.tools import TOOL_NAMES

        self.descriptor = replace(
            self.descriptor,
            id="codegem",
            name="CodeGem",
            description="Six-tool Python coding harness for Gemini and Gemma",
            metadata={
                "tools": list(TOOL_NAMES),
                "pure_permissions": True,
                "execution_contract": execution_contract(
                    runtime="codegem", continuity="native-resume"
                ).to_dict(),
                "session_format": "codegem-jsonl-v1",
            },
        )

    async def resume(self, session):
        if session.harness_id != "codegem":
            raise ValueError("CodeGem cannot resume another harness's session")
        if session.session_id in self._sessions:
            return self._refs[session.session_id]
        metadata = dict(session.metadata)
        cwd = Path(metadata.get("working_directory") or Path.cwd()).expanduser().resolve()
        if not metadata.get("session_path"):
            from superqode.pipy.config import session_index_for

            root = Path(
                (metadata.get("runtime_config") or {}).get("session_root")
                or cwd / ".superqode" / "codegem" / "sessions"
            )
            index = session_index_for(cwd, root)
            if index.is_file():
                metadata["session_path"] = json.loads(index.read_text()).get(session.session_id)
        request = HarnessCreateRequest(
            harness_id="codegem",
            session_id=session.session_id,
            provider=metadata.get("provider", ""),
            model=metadata.get("model", ""),
            working_directory=cwd,
            metadata=metadata,
        )
        return await self.create(request)

    async def _open(self, request, working_directory, *, session_path=None):
        if self._session_factory:
            return await self._session_factory(request, working_directory, session_path)
        from superqode.codegem.profiles import resolve_profile
        from superqode.codegem.provider import CodeGemStream
        from superqode.codegem.prompt import build_prompt
        from superqode.codegem.tools import create_tools
        from superqode.pipy.ai.models import resolve_model
        from superqode.pipy.coding_session import CodingSessionOptions, PiPyCodingSession
        from superqode.pipy.compaction import CompactionSettings
        from .pipy_governance import guard_pipy_tools, mark_policy_denial

        config = dict(request.metadata.get("runtime_config") or {})
        if config.get("mcp") or config.get("mcp_servers"):
            raise ValueError("CodeGem has exactly six tools; MCP extensions are unsupported")
        profile = resolve_profile(request.model, request.provider)
        model = resolve_model(
            request.model,
            provider=request.provider,
            context_window=config.get("context_window"),
            supports_reasoning=profile.thinking,
        )
        if profile.family == "gemma" and request.provider != "google":
            server_context = None
            if config.get("context_window") is None:
                from superqode.codegem.provider import discover_server_context

                # vLLM and llama.cpp allocate context at server start; use
                # the size the server reports when it reports one.
                server_context = await discover_server_context(
                    request.provider, config, request.model
                )
            if server_context:
                model = replace(model, context_window=server_context)
            elif config.get("context_window") is None:
                # A model's maximum context is not a sensible default KV allocation
                # on a laptop. Keep local runs bounded and compaction enabled even
                # for imported models absent from the catalog. Users can opt up.
                model = replace(model, context_window=min(model.context_window or 32768, 32768))
            if model.context_window < 1024:
                raise ValueError("CodeGem context_window must be at least 1024 tokens")
            config.setdefault("max_output_tokens", min(8192, model.context_window // 4))
        gemini4 = profile.family == "gemini" and profile.generation == 4
        default_reserve = 65536 if gemini4 else 32768 if profile.family == "gemini" else 8192
        default_keep_recent = 32768 if gemini4 else 8192
        reserve = min(
            int(config.get("reserve_tokens", default_reserve)),
            model.context_window // 4 if model.context_window else default_reserve,
        )
        keep_recent = min(int(config.get("keep_recent_tokens", default_keep_recent)), reserve)
        from superqode.codegem.api.config import resolve as api_settings, skill_directories

        from uuid import uuid4

        config["api_session_id"] = request.session_id or "codegem"
        config["api_run_id"] = uuid4().hex
        api_enabled = (
            not config.get("no_tools")
            and config.get("execution_policy", {}).get("allow_shell", True)
            and api_settings(working_directory, config.get("gemini_api"))["enabled"]
        )
        tools = [] if config.get("no_tools") else create_tools(working_directory, config=config)
        policy = config.get("execution_policy", {})
        guarded = []
        for tool in tools:
            permission = (
                "allow_shell"
                if tool.name in {"bash", "python"}
                else "allow_write"
                if tool.name in {"write", "edit"}
                else "allow_read"
            )
            if policy.get(permission, True):
                guarded.append(tool)
            else:

                async def denied(call_id, args, signal=None, on_update=None, *, name=tool.name):
                    raise PermissionError(f"CodeGem execution policy denies {name}")

                guarded.append(replace(tool, execute_fn=denied))
        provider_stream = CodeGemStream(config)
        stream_fn = provider_stream
        token_limit = request.metadata.get("agent_max_tokens")
        if token_limit is not None:

            def stream_fn(model, context, stream_options):
                return provider_stream(
                    model, context, replace(stream_options, max_tokens=token_limit)
                )

        options = CodingSessionOptions(
            cwd=working_directory,
            model=model,
            stream_fn=stream_fn,
            tool_names=(),
            extra_tools=tuple(guarded),
            tool_transform=guard_pipy_tools,
            custom_prompt=build_prompt(
                working_directory,
                extra="\n\n".join(
                    filter(
                        None,
                        [
                            config.get("append_system_prompt", ""),
                            "For media, document analysis or research, read the codegem-gemini-api skill. "
                            "Use superqode-codegem-api via bash (timeout 300 for installation). "
                            "It installs the latest Gemini API CLI (gemini-api) only when an API task needs it. "
                            "Never call the unrelated `gemini` CLI or silently fall back to `agy`, SVG, or `sips` "
                            "when the user asks for Gemini API CLI. Use an AI Studio API key only, "
                            "not Antigravity, Google One, or an OAuth token. "
                            "If superqode-codegem-api is disabled or missing that key, stop and tell the user clearly."
                            if api_enabled
                            else "",
                        ],
                    )
                ),
                context_files=config.get("context_files", True),
            ),
            include_context_files=False,
            include_system_prompt_files=False,
            skill_directories=skill_directories(
                working_directory, config.get("skill_directories"), enabled=api_enabled
            ),
            include_prompt_templates=config.get("include_prompt_templates", True),
            session_root=Path(
                config.get("session_root")
                or working_directory / ".superqode" / "codegem" / "sessions"
            ),
            max_turns=int(config.get("max_turns", 64)),
            # Reserve output space without imposing Gemini-sized budgets on local Gemma.
            compaction_settings=CompactionSettings(
                reserve_tokens=reserve,
                keep_recent_tokens=keep_recent,
            ),
        )
        path = session_path or request.metadata.get("session_path")
        if path and Path(path).is_file():
            session = await PiPyCodingSession.resume(options, session_path=path)
            from superqode.pipy.session.entries import MessageEntry
            from superqode.pipy.messages import AssistantMessage

            for entry in await session.session.get_branch():
                if isinstance(entry, MessageEntry) and isinstance(entry.message, AssistantMessage):
                    previous = entry.message
                    if (previous.model, previous.provider) != (
                        options.model.id,
                        options.model.provider,
                    ):
                        raise ValueError("Start a new CodeGem session when changing the model")
        else:
            session = await PiPyCodingSession.create(options)
        session.harness.on("tool_result", mark_policy_denial)
        if request.session_id:
            self._streams[request.session_id] = provider_stream
        return session

    async def send(self, session, message):
        coding = await self._require(session)
        from superqode.pipy.messages import ImageContent
        from superqode.pipy.ai.gateway import _gateway_content

        images = [
            ImageContent(data=e["data"], mime_type=e["mime_type"])
            for e in message.metadata.get("images", [])
        ]
        if images:
            _gateway_content(images)
        yield HarnessEvent(
            type="model.requested",
            data={
                "provider": session.metadata.get("provider"),
                "model": session.metadata.get("model"),
                "runtime": "codegem",
            },
        )
        yield HarnessEvent(
            type="message.created", data={"role": "user", "content": message.content}
        )
        final = None
        async for event in coding.prompt_events(message.content, images):
            if event.type == "turn_end":
                final = event.message
            if event.type == "agent_end" and final and final.stop_reason != "stop":
                if final.stop_reason in {"toolUse", "length"}:
                    reason = "max_turns" if final.stop_reason == "toolUse" else "max_output_tokens"
                    yield HarnessEvent(
                        type="error",
                        data={"error": f"CodeGem reached {reason}; resume to continue"},
                    )
                yield HarnessEvent(
                    type="run_end",
                    data={
                        "status": "incomplete"
                        if final.stop_reason in {"toolUse", "length"}
                        else "failed"
                    },
                )
                continue
            for translated in translate_event(event, runtime="codegem"):
                yield translated
            details = getattr(getattr(event, "result", None), "details", None)
            if isinstance(details, dict):
                for job in details.get("gemini_api_jobs", []):
                    yield HarnessEvent(type="codegem.api.job", data=job)
                    for artifact in job.get("artifacts", []):
                        yield HarnessEvent(
                            type="artifact.created", data={**artifact, "job_id": job["job_id"]}
                        )

    async def close(self, session):
        coding = self._sessions.get(session.session_id)
        if coding is not None:
            await coding.abort()
        stream = self._streams.pop(session.session_id, None)
        if stream is not None and hasattr(stream, "aclose"):
            await stream.aclose()
        await super().close(session)
