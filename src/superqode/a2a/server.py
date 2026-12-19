"""Expose a SuperQode Harness Protocol session through A2A 1.0.

The wire protocol is implemented by the official ``a2a-sdk`` package.  This
module is deliberately only an adapter: A2A owns discovery, task lifecycle,
streaming, and transport semantics while SuperQode owns harness execution and
its durable event ledger.
"""

from __future__ import annotations

import asyncio
import hmac
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from fastapi import FastAPI

    from superqode.agent.loop import AgentConfig
    from superqode.harness import HarnessProtocolController, HarnessSessionRef, HarnessSpec

from superqode.a2a.context import (
    ContextOwnershipError,
    ContextOwnerStore,
    SuperQodeA2AUser,
    caller_principal,
    request_principal,
)
from superqode.a2a.keys import ANONYMOUS_TIER, AccessDecision, decide_access
from superqode.a2a.limits import RateLimiter, RateLimitPolicy
from superqode.a2a.supergauge import declaration as supergauge_declaration
from superqode.gauge.version import CHECKER_SPEC_ID, CHECKER_VERSION, CHECKER_SOURCE_COMMIT


#: The version reported in the Agent Card.
#:
#: This is deliberately not the SuperQode package version.  A2A defines this
#: field as the version of the *agent*, and callers use it to notice that the
#: interface changed.  Tying it to the package version meant every PyPI
#: release invalidated the published card, which is how the card at the
#: discovery origin drifted out of date: the release cadence set the
#: republication cadence, rather than actual interface changes doing so.
#:
#: Bump this by hand when the interface URL, capabilities, auth policy, or
#: skills change.  Nothing else should move it.
AGENT_CARD_VERSION = "1.3"


def _package_version() -> str:
    """Return the running SuperQode version, for diagnostics only."""
    from superqode import __version__

    return __version__


class A2AServerConfig(BaseModel):
    """Runtime and discovery settings for the A2A bridge."""

    supergauge_extension_enabled: bool = False
    name: str = "SuperQode"
    description: str = (
        "Design a Software Factory, validate its spec, and audit submitted evidence over A2A. "
        "Free keyless trial (10 req/min, single-turn, no repository access, no code execution, "
        "no release authorization). Run protected SuperGauge verification locally in Factory "
        "Studio or contact hello@super-agentic.ai."
    )
    version: str = AGENT_CARD_VERSION
    url: str = "http://127.0.0.1:8000"
    documentation_url: str = "https://github.com/SuperagenticAI/superqode"
    skill_id: str = "superqode-harness"
    skill_name: str = "SuperQode Harness"
    skill_description: str = (
        "Run versioned coding-agent harnesses with controlled execution, evaluation, and evidence"
    )
    provider: str = "openai"
    model: str = "gpt-5.4"
    working_directory: Path = Field(default_factory=Path.cwd)
    task_store_path: Path | None = Path(".superqode/a2a/tasks.sqlite3")
    streaming: bool = True
    push_notifications: bool = False
    #: Operator token. Predates signed keys; kept so an existing deployment
    #: keeps working, and useful as a break-glass credential.
    bearer_token: str | None = None
    #: Secret that signs and verifies customer keys. Falls back to
    #: SUPERQODE_A2A_KEY_SECRET when unset.
    key_secret: str | None = None
    #: Serve callers who present no credential at all.
    #:
    #: The anonymous tier answers from the local Hub with no model call, so it
    #: costs nothing to serve.  Keeping it open is also what makes the agent
    #: registrable on platforms whose registration offers OAuth or nothing,
    #: with no field for a bearer token.
    allow_anonymous: bool = True
    #: Requests per minute for a caller with no credential.
    anonymous_per_minute: int = 10
    #: Requests per minute for a caller presenting a valid key.
    keyed_per_minute: int = 60
    #: Requests per day across every caller, as a backstop for the case where
    #: per-caller accounting has a gap. Zero disables it.
    global_per_day: int = 5_000
    #: Read a keyed caller's request with a model before ranking.  Anonymous
    #: callers always use the keyword parser, so the open tier stays free.
    understand_requests: bool = True
    shortlist_skill_id: str = "harness-shortlist"
    shortlist_skill_name: str = "Harness Shortlist"
    shortlist_skill_description: str = (
        "Search the curated Harness Hub for third-party coding agents and harnesses "
        "matching stated constraints. Returns a ranked catalogue shortlist with "
        "licence and setup details. SuperQode's own harnesses are excluded from the "
        "ranking and disclosed separately"
    )
    #: Serve the shortlist skill.  It needs no repository, no model call and no
    #: sandbox, which is what makes it answerable on a public endpoint.
    shortlist_enabled: bool = True
    #: Serve stateless Software Factory & SuperGauge skills (factory-blueprint,
    #: factory-validate, supergauge-audit). Pure Python, zero shell execution,
    #: and zero model spend, so they are safe on public endpoints.
    factory_skills_enabled: bool = True
    #: Serve the harness skill, which executes a HarnessSpec against
    #: ``working_directory``.
    #:
    #: The default is permissive because the library is normally embedded or
    #: bound to loopback, where the caller and the repository are the same
    #: person.  Exposing it on a remote endpoint is a different proposition:
    #: the bound spec decides what an accepted request may do, and the default
    #: coding template allows shell and writes with no sandbox isolation.  The
    #: CLI therefore turns this off for remote binds unless asked otherwise.
    harness_skill_enabled: bool = True
    credit_store_path: Path | None = None
    require_harness_entitlement: bool = False
    harness_credit_cost: int = Field(default=1, ge=1, le=1_000_000)
    hosted_task_timeout: float = Field(default=120, gt=0, le=3600)
    hosted_max_turns: int = Field(default=8, ge=1, le=128)
    hosted_max_input_bytes: int = Field(default=128000, ge=1, le=4000000)
    hosted_max_output_bytes: int = Field(default=1000000, ge=1, le=16000000)
    #: Maximum raw HTTP request body size accepted before JSON/YAML parsing (256 KB).
    #: Zero disables the pre-parse size guard.
    max_request_bytes: int = Field(default=262_144, ge=0, le=16_000_000)
    #: Bounded retention for the in-memory task store (--no-task-store).
    memory_task_store_max_tasks: int = Field(default=500, ge=1, le=50_000)
    memory_task_store_ttl_seconds: float = Field(default=900.0, gt=0, le=86_400.0)
    #: Maximum serialized JSON artifact bytes emitted by public skills.
    max_public_response_bytes: int = Field(default=524_288, ge=4096, le=8_000_000)
    #: How long a fetched Agent Card may be reused, in seconds.
    #:
    #: Registries and gateways poll the card. Without a freshness window they
    #: either refetch on every call or cache it forever at their own
    #: discretion, and the specification asks the server to say which it wants
    #: (section 8.6.1). The card only changes when the process restarts, so
    #: this can be generous.
    card_cache_max_age: int = 300
    #: Must resolve.  Host platforms render this in their agent gallery, and a
    #: dead URL shows as a broken image rather than as no image.
    #: ``scripts/check_published_agent_card.py`` verifies it.
    icon_url: str = "https://superqode.dev/assets/superqode.png"
    jsonrpc_path: str = "/"
    #: Also advertise and serve the A2A 0.3 wire format.  Gemini Enterprise,
    #: Foundry Agent Service, and Agent Registry all still accept 0.3 cards,
    #: and some of their documented flows only show 0.3.
    legacy_v0_3: bool = True


#: JSON-RPC error code for ContentTypeNotSupportedError, from the A2A
#: specification's error table.
CONTENT_TYPE_NOT_SUPPORTED = -32005


def _unsupported_content_type(request: Any, config: "A2AServerConfig", sdk: dict[str, Any]) -> Any:
    """Reject a JSON-RPC POST whose media type is not JSON.

    Returned as a JSON-RPC envelope rather than an HTTP 415 because the error
    belongs to the JSON-RPC layer: the caller reached the right endpoint and
    framed the request wrongly, and a JSON-RPC client reads ``error.code``.
    """
    if request.method != "POST" or request.url.path != config.jsonrpc_path:
        return None
    media_type = (request.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    # An absent header is tolerated: some clients omit it and the body still
    # parses. Only a media type that is present and wrong is refused.
    if not media_type or media_type == "application/json" or media_type.endswith("+json"):
        return None
    return sdk["JSONResponse"](
        status_code=200,
        content={
            "jsonrpc": "2.0",
            "id": None,
            "error": {
                "code": CONTENT_TYPE_NOT_SUPPORTED,
                "message": "ContentTypeNotSupportedError",
                "data": {
                    "received": media_type,
                    "supported": ["application/json"],
                },
            },
        },
    )


#: Paths the SDK serves the Agent Card on. The 0.3 name is still fetched by
#: hosts that have not moved to the 1.0 filename.
AGENT_CARD_PATHS = frozenset({"/.well-known/agent-card.json", "/.well-known/agent.json"})


def _card_validators(server: "A2AServer") -> tuple[str, str]:
    """Return a stable ``(etag, last_modified)`` pair for the Agent Card.

    The card is fixed for the life of the process, so both are computed once
    and reused. The ETag is a hash of the exact bytes served, which is what
    makes a conditional request answerable without re-serializing.
    """
    cached = getattr(server, "_card_validators_cache", None)
    if cached is not None:
        return cached
    import hashlib
    from email.utils import formatdate

    digest = hashlib.sha256(server.agent_card_json().encode("utf-8")).hexdigest()[:32]
    validators = (f'"{digest}"', formatdate(usegmt=True))
    server._card_validators_cache = validators
    return validators


class SuperQodeA2AExecutor:
    """Map each A2A context to one resumable Harness Protocol session."""

    def __init__(self, controller: HarnessProtocolController, config: A2AServerConfig) -> None:
        self.controller = controller
        self.config = config
        self._sessions: dict[str, HarnessSessionRef] = {}
        self._task_sessions: dict[str, HarnessSessionRef] = {}
        self._owners = ContextOwnerStore()
        self._session_lock = asyncio.Lock()
        from .billing import CreditLedger

        self._credits = CreditLedger(config.credit_store_path) if config.credit_store_path else None
        if config.require_harness_entitlement and self._credits is None:
            raise ValueError("Paid harness execution requires an authoritative credit_store_path")

    async def execute(self, context: Any, event_queue: Any) -> None:
        sdk = _a2a_sdk()
        message = getattr(context, "message", None)
        if message is not None:
            parts = getattr(message, "parts", None) or []
            if len(parts) > 8:
                from a2a.utils.errors import InvalidParamsError

                raise InvalidParamsError("Send at most 8 message parts.")
            if not self.config.harness_skill_enabled and any(
                (hasattr(p, "HasField") and (p.HasField("raw") or p.HasField("url"))) for p in parts
            ):
                from a2a.utils.errors import InvalidParamsError

                raise InvalidParamsError("Only text or JSON data parts are supported.")
        task_id = _required_id(context.task_id, "task")
        context_id = _required_id(context.context_id, "context")
        updater = sdk["TaskUpdater"](event_queue, task_id, context_id)

        if context.current_task is None:
            await event_queue.enqueue_event(
                sdk["Task"](
                    id=task_id,
                    context_id=context_id,
                    status=sdk["TaskStatus"](state=sdk["TaskState"].TASK_STATE_SUBMITTED),
                )
            )
        await updater.start_work()

        user_input = _extract_request_input(context)
        principal = caller_principal(context)
        try:
            self._owners.claim(
                context_id,
                principal,
                stored_owner=self._stored_owner(context_id),
            )
        except ContextOwnershipError as exc:
            await updater.failed(updater.new_agent_message([sdk["Part"](text=str(exc))]))
            return

        from .supergauge import URI as gauge_uri, process as process_gauge

        if self.config.supergauge_extension_enabled and gauge_uri in getattr(
            context, "requested_extensions", set()
        ):
            from a2a.utils.errors import InvalidParamsError

            try:
                data_parts = [p for p in message.parts if p.HasField("data")]
                if len(data_parts) != 1 or gauge_uri not in message.extensions:
                    raise ValueError(
                        "SuperGauge requires one JSON data part and Message.extensions activation"
                    )
                from google.protobuf.json_format import MessageToDict

                payload = _restore_protobuf_ints(MessageToDict(data_parts[0])["data"])
                result = process_gauge(payload)
            except (ValueError, TypeError, KeyError) as exc:
                raise InvalidParamsError(str(exc)) from exc
            await updater.add_artifact(
                [_json_data_part(sdk, result)],
                artifact_id=f"supergauge-{task_id}",
                name="SuperGauge audit"
                if payload["operation"] == "audit-record"
                else "SuperGauge exchange",
                extensions=[gauge_uri],
                metadata={gauge_uri: {"operation": payload["operation"]}},
                last_chunk=True,
            )
            await updater.complete(
                updater.new_agent_message(
                    [
                        sdk["Part"](
                            text="SuperGauge record processed; no release authorization granted."
                        )
                    ]
                )
            )
            return

        public_skill = self._resolve_public_skill(context, user_input)
        if public_skill == self.config.shortlist_skill_id:
            await self._answer_shortlist(
                updater,
                sdk,
                user_input,
                artifact_id=f"shortlist-{task_id}",
                tier=caller_tier(context),
            )
            return
        if public_skill in {
            "factory-blueprint",
            "factory-validate",
            "supergauge-audit",
            "overview",
        }:
            await self._answer_factory_skill(
                updater,
                sdk,
                public_skill,
                user_input,
                artifact_id=f"{public_skill}-{task_id}",
            )
            return

        if not self.config.harness_skill_enabled:
            # Refuse rather than fall through.  The card does not advertise
            # the harness skill in this mode, so a request that reaches here
            # asked for work this deployment does not offer.
            public_list = ", ".join(self._public_skill_ids())
            await updater.failed(
                updater.new_agent_message(
                    [
                        sdk["Part"](
                            text=(
                                "This endpoint does not run harnesses. It answers "
                                f"public skills ({public_list}) only. "
                                "Run SuperQode against your own repository to execute "
                                "a harness."
                            )
                        )
                    ]
                )
            )
            return

        customer = ""
        credit_job = task_id
        if self.config.require_harness_entitlement:
            import hashlib

            call_state = getattr(getattr(context, "call_context", None), "state", None) or {}
            customer = str(call_state.get("customer") or "")
            if len(user_input.encode()) > self.config.hosted_max_input_bytes:
                await updater.failed(
                    updater.new_agent_message(
                        [sdk["Part"](text="Hosted task input allowance exceeded")]
                    )
                )
                return
            if not customer or caller_tier(context) in {"anonymous", "operator"}:
                await updater.failed(
                    updater.new_agent_message(
                        [
                            sdk["Part"](
                                text="This hosted skill requires an entitled customer account"
                            )
                        ]
                    )
                )
                return
            metadata = _request_metadata(context)
            if "superqodeMaxCredits" in metadata:
                import math

                ceiling = metadata["superqodeMaxCredits"]
                if (
                    metadata.get("superqodeBudgetVersion") != 1
                    or isinstance(ceiling, bool)
                    or not isinstance(ceiling, (int, float))
                    or not math.isfinite(ceiling)
                    or ceiling != int(ceiling)
                    or ceiling < self.config.harness_credit_cost
                ):
                    await updater.failed(
                        updater.new_agent_message(
                            [
                                sdk["Part"](
                                    text="Hosted tariff exceeds the caller's admitted credit ceiling"
                                )
                            ]
                        )
                    )
                    return
            fingerprint = hashlib.sha256(
                json.dumps(
                    {"input": user_input, "context": context_id, "skill": self.config.skill_id},
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            try:
                _, admitted = self._credits.reserve(
                    customer,
                    credit_job,
                    fingerprint,
                    skill=self.config.skill_id,
                    credits=self.config.harness_credit_cost,
                )
                if not admitted:
                    raise PermissionError(
                        "This computation was already admitted; retrieve its task or reconcile it"
                    )
            except (PermissionError, ValueError) as error:
                await updater.failed(updater.new_agent_message([sdk["Part"](text=str(error))]))
                return
        try:
            session = await self._session_for(context_id, principal)
        except ContextOwnershipError as exc:
            await updater.failed(updater.new_agent_message([sdk["Part"](text=str(exc))]))
            if customer:
                self._credits.settle(customer, credit_job, 0)
            return
        self._task_sessions[task_id] = session
        artifact_id = f"superqode-{task_id}"
        content: list[str] = []
        artifact_started = False
        pending_chunk: str | None = None

        turns = 0
        output_bytes = 0
        try:
            async for event in self._bounded_events(session, user_input):
                if event.type == "model.response":
                    turns += 1
                    if (
                        self.config.require_harness_entitlement
                        and turns > self.config.hosted_max_turns
                    ):
                        await self.controller.cancel(session)
                        raise RuntimeError("Hosted task turn allowance exhausted")
                if event.type == "message.delta":
                    chunk = str(event.data.get("text") or "")
                    if chunk:
                        output_bytes += len(chunk.encode())
                        if (
                            self.config.require_harness_entitlement
                            and output_bytes > self.config.hosted_max_output_bytes
                        ):
                            await self.controller.cancel(session)
                            raise RuntimeError("Hosted task output allowance exceeded")
                        content.append(chunk)
                        if pending_chunk is not None:
                            await updater.add_artifact(
                                [sdk["Part"](text=pending_chunk)],
                                artifact_id=artifact_id,
                                name="SuperQode response",
                                append=artifact_started,
                                last_chunk=False,
                            )
                            artifact_started = True
                        pending_chunk = chunk
                elif event.type == "message.created" and event.data.get("role") == "assistant":
                    final_text = str(event.data.get("content") or "")
                    if final_text and not content:
                        if (
                            self.config.require_harness_entitlement
                            and len(final_text.encode()) > self.config.hosted_max_output_bytes
                        ):
                            raise RuntimeError("Hosted task output allowance exceeded")
                        content.append(final_text)
                elif event.type == "run.failed":
                    await updater.failed(
                        updater.new_agent_message(
                            [sdk["Part"](text=str(event.data.get("error") or "Harness run failed"))]
                        )
                    )
                    return
                elif event.type == "run.cancelled":
                    await updater.cancel()
                    return
                elif event.type == "run.completed" and event.data.get("status") == "needs_approval":
                    await updater.requires_input(
                        updater.new_agent_message(
                            [
                                sdk["Part"](
                                    text="SuperQode requires approval before it can continue."
                                )
                            ]
                        )
                    )
                    return

            final_text = "".join(content)
            if pending_chunk is not None:
                await updater.add_artifact(
                    [sdk["Part"](text=pending_chunk)],
                    artifact_id=artifact_id,
                    name="SuperQode response",
                    append=artifact_started,
                    last_chunk=True,
                )
            elif final_text:
                await updater.add_artifact(
                    [sdk["Part"](text=final_text)],
                    artifact_id=artifact_id,
                    name="SuperQode response",
                    last_chunk=True,
                )
            await updater.complete(
                updater.new_agent_message(
                    [sdk["Part"](text=final_text or "SuperQode completed the harness run.")],
                    # camelCase: the A2A spec requires it for JSON field names
                    # (specification 5.5), and the TCK's DM-SERIAL-001 check
                    # rejects any snake_case key anywhere in a response.
                    metadata={"superqodeSessionId": session.session_id},
                )
            )
        except Exception as error:
            await updater.failed(updater.new_agent_message([sdk["Part"](text=str(error))]))
        finally:
            if customer:
                # Bounded task tariff, charged once after execution. A process
                # crash leaves the reservation outstanding for reconciliation.
                self._credits.settle(customer, credit_job, self.config.harness_credit_cost)
            self._task_sessions.pop(task_id, None)

    async def _bounded_events(self, session, user_input):
        if not self.config.require_harness_entitlement:
            async for event in self.controller.send(session, user_input):
                yield event
            return
        try:
            async with asyncio.timeout(self.config.hosted_task_timeout):
                async for event in self.controller.send(session, user_input):
                    yield event
        except TimeoutError:
            await self.controller.cancel(session)
            raise RuntimeError("Hosted task deadline expired") from None

    def _public_skill_ids(self) -> list[str]:
        ids: list[str] = []
        if self.config.factory_skills_enabled:
            ids.extend(["factory-blueprint", "factory-validate", "supergauge-audit"])
        if self.config.shortlist_enabled:
            ids.append(self.config.shortlist_skill_id)
        return ids

    def _resolve_public_skill(self, context: Any, user_input: str) -> str | None:
        """Route a request to one of the stateless public skills when appropriate."""
        requested = _requested_skill(context)
        if requested:
            if requested == self.config.shortlist_skill_id and self.config.shortlist_enabled:
                return self.config.shortlist_skill_id
            if (
                requested in {"factory-blueprint", "factory-validate", "supergauge-audit"}
                and self.config.factory_skills_enabled
            ):
                return requested
            return None

        lowered = user_input.casefold().strip()

        if self.config.factory_skills_enabled:
            parsed_input = _try_parse_json_dict(user_input)
            if parsed_input is not None:
                if isinstance(parsed_input.get("diff"), str) or isinstance(
                    parsed_input.get("record"), dict
                ):
                    return "supergauge-audit"
                if isinstance(parsed_input.get("yaml"), str) or "apiVersion" in parsed_input:
                    return "factory-validate"
                if any(
                    k in parsed_input
                    for k in (
                        "archetype",
                        "deliveryMode",
                        "delivery_mode",
                        "testCommand",
                        "test_command",
                        "reviewerModel",
                        "reviewer_model",
                    )
                ):
                    return "factory-blueprint"

            # 1. Explicit FactorySpec YAML/JSON -> factory-validate
            if (
                ("apiversion:" in lowered and "superqode.dev" in lowered)
                or ("orchestration:" in lowered and "stages:" in lowered)
                or any(
                    phrase in lowered
                    for phrase in (
                        "validate factory",
                        "validate my factory",
                        "audit factory.yaml",
                        "check factory.yaml",
                        "lint factory.yaml",
                    )
                )
            ):
                return "factory-validate"

            # 2. Unified git diff or SuperGauge AQR -> supergauge-audit
            if (
                "diff --git" in user_input
                or ("\n@@ " in user_input and ("\n+" in user_input or "\n-" in user_input))
                or "sg/software-factory" in lowered
                or "advisory_judges" in lowered
                or "advisoryjudges" in lowered
                or "schema_version" in lowered
                or any(
                    phrase in lowered
                    for phrase in (
                        "supergauge",
                        "audit aqr",
                        "quality record",
                        "tests_preserved",
                        "test tampering",
                        "verify diff",
                        "audit diff",
                        "check diff",
                    )
                )
            ):
                return "supergauge-audit"

            # 3. Software factory design / blueprint request -> factory-blueprint
            if any(
                phrase in lowered
                for phrase in (
                    "software factory",
                    "factory blueprint",
                    "design a factory",
                    "build a factory",
                    "create a factory",
                    "factory.yaml",
                    "workflow archetype",
                    "amp-ship-fast",
                    "warp-issue-to-pr",
                    "parallel-review-qa",
                    "kiro-full-loop",
                    "ship to main",
                    "ship-to-main",
                    "direct to main",
                    "direct_main",
                    "stage flowchart",
                )
            ):
                return "factory-blueprint"

        if self.config.shortlist_enabled:
            asks_for_choice = any(
                phrase in lowered
                for phrase in (
                    "which harness",
                    "what harness",
                    "which coding agent",
                    "what coding agent",
                    "recommend a harness",
                    "recommend an harness",
                    "harness recommendation",
                    "shortlist",
                    "which runtime",
                    "what are our options",
                )
            )
            if asks_for_choice:
                return self.config.shortlist_skill_id

        if not self.config.harness_skill_enabled:
            # On public/remote endpoints, never refuse greetings or free prose.
            clean_greeting = lowered.strip(" ?!.,")
            if self.config.factory_skills_enabled and clean_greeting in {
                "",
                "hi",
                "hello",
                "hey",
                "help",
                "ping",
                "what can you do",
                "capabilities",
                "skills",
            }:
                return "overview"
            if self.config.shortlist_enabled:
                return self.config.shortlist_skill_id
            if self.config.factory_skills_enabled:
                return "factory-blueprint"

        return None

    async def _answer_factory_skill(
        self,
        updater: Any,
        sdk: dict[str, Any],
        skill_id: str,
        user_input: str,
        *,
        artifact_id: str,
    ) -> None:
        """Execute a stateless Software Factory or SuperGauge skill with zero model calls."""
        from superqode.a2a.factory_skills import (
            audit_supergauge,
            camelize_payload,
            design_factory_blueprint,
            render_capabilities_overview,
            validate_factory_spec,
        )

        if skill_id == "factory-blueprint":
            markdown, payload = await asyncio.to_thread(design_factory_blueprint, user_input)
            title = "Software Factory blueprint"
        elif skill_id == "factory-validate":
            markdown, payload = await asyncio.to_thread(validate_factory_spec, user_input)
            title = "Factory Spec validation report"
        elif skill_id == "supergauge-audit":
            markdown, payload = await asyncio.to_thread(audit_supergauge, user_input)
            title = "SuperGauge audit receipt"
        else:
            markdown, payload = render_capabilities_overview()
            title = "SuperQode A2A capabilities"

        camel_payload = camelize_payload(payload)
        encoded_json = json.dumps(camel_payload, separators=(",", ":"), ensure_ascii=False).encode(
            "utf-8"
        )
        if len(encoded_json) > self.config.max_public_response_bytes:
            camel_payload = {
                "resultSchemaVersion": str(camel_payload.get("resultSchemaVersion") or "1.0"),
                "skill": skill_id,
                "outcome": str(camel_payload.get("outcome") or "reviewRequired"),
                "authorizationGranted": False,
                "truncated": True,
                "reason": "Structured JSON result exceeded public response byte bound.",
            }
        await updater.add_artifact(
            [sdk["Part"](text=markdown)],
            artifact_id=artifact_id,
            name=title,
            last_chunk=True,
        )
        await updater.add_artifact(
            [_json_data_part(sdk, camel_payload)],
            artifact_id=f"{artifact_id}-json",
            name=f"{title} (JSON)",
            last_chunk=True,
        )
        await updater.complete(
            updater.new_agent_message(
                [sdk["Part"](text=markdown)],
                metadata={
                    "superqodeSkill": skill_id,
                    "superqodeResult": camel_payload,
                },
            )
        )

    async def _answer_shortlist(
        self,
        updater: Any,
        sdk: dict[str, Any],
        user_input: str,
        *,
        artifact_id: str,
        tier: str = ANONYMOUS_TIER,
    ) -> None:
        """Answer from the Harness Hub without touching a repository.

        A caller presenting a key has their request read by a model, which
        turns prose into constraints properly instead of matching substrings.
        An anonymous caller gets the keyword parser, which costs nothing to
        run and is what keeps the open tier free to serve.
        """
        from superqode.a2a.shortlist import build_shortlist, render_shortlist

        constraints = None
        understood = False
        if (
            tier != ANONYMOUS_TIER
            and self.config.understand_requests
            and not self.config.require_harness_entitlement
        ):
            from superqode.a2a.understand import understand_request

            constraints, understood = await asyncio.to_thread(
                understand_request,
                user_input,
                provider=self.config.provider,
                model=self.config.model,
            )

        shortlist = await asyncio.to_thread(build_shortlist, user_input, constraints=constraints)
        text = render_shortlist(shortlist)
        shortlist_payload = shortlist.to_dict()
        await updater.add_artifact(
            [sdk["Part"](text=text)],
            artifact_id=artifact_id,
            name="Harness shortlist",
            last_chunk=True,
        )
        await updater.add_artifact(
            [_json_data_part(sdk, shortlist_payload)],
            artifact_id=f"{artifact_id}-json",
            name="Harness shortlist (JSON)",
            last_chunk=True,
        )
        await updater.complete(
            updater.new_agent_message(
                [sdk["Part"](text=text)],
                metadata={
                    "superqodeSkill": self.config.shortlist_skill_id,
                    "superqodeShortlist": shortlist_payload,
                    "superqodeUnderstood": understood,
                },
            )
        )

    async def cancel(self, context: Any, event_queue: Any) -> None:
        from superqode.harness import HarnessCapabilityError

        sdk = _a2a_sdk()
        task_id = _required_id(context.task_id, "task")
        context_id = _required_id(context.context_id, "context")
        principal = caller_principal(context)
        owner = self._owners.owner_of(context_id) or self._stored_owner(context_id)
        if owner and owner != principal:
            return
        session = self._task_sessions.get(task_id)
        if session is not None:
            try:
                await self.controller.cancel(session)
            except HarnessCapabilityError:
                # The official handler already cancels execute().  Some harness
                # adapters do not also expose an out-of-band cancel capability.
                pass
        await sdk["TaskUpdater"](event_queue, task_id, context_id).cancel()

    def _stored_owner(self, context_id: str) -> str | None:
        record = self.controller.store.get_session(f"a2a-{context_id}")
        if record is None:
            return None
        owner = str((record.metadata or {}).get("a2a_owner") or "").strip()
        return owner or None

    async def _session_for(self, context_id: str, principal: str) -> HarnessSessionRef:
        from superqode.harness import HarnessCreateRequest

        async with self._session_lock:
            cached = self._sessions.get(context_id)
            if cached is not None:
                return cached

            session_id = f"a2a-{context_id}"
            stored = self.controller.store.get_session(session_id)
            if stored is not None:
                stored_owner = str((stored.metadata or {}).get("a2a_owner") or "").strip()
                if stored_owner and stored_owner != principal:
                    raise ContextOwnershipError(context_id)
                session = await self.controller.resume(session_id)
            else:
                descriptor = self.controller.descriptors()[0]
                session = await self.controller.create(
                    HarnessCreateRequest(
                        harness_id=descriptor.id,
                        provider=self.config.provider,
                        model=self.config.model,
                        working_directory=self.config.working_directory.resolve(),
                        session_id=session_id,
                        metadata={
                            "transport": "a2a",
                            "a2a_context_id": context_id,
                            "a2a_owner": principal,
                        },
                    )
                )
            self._sessions[context_id] = session
            return session


class A2AServer:
    """A2A 1.0 FastAPI application backed by a Harness Protocol controller."""

    def __init__(
        self,
        controller: HarnessProtocolController,
        config: A2AServerConfig | None = None,
        task_store: Any | None = None,
    ) -> None:
        self.controller = controller
        self.config = config or A2AServerConfig()
        if not controller.descriptors():
            raise ValueError("A2A serving requires at least one Harness Protocol adapter")
        self._task_store_override = task_store
        self._task_engine: Any | None = None
        self.limiter = RateLimiter(
            RateLimitPolicy(
                anonymous_per_minute=self.config.anonymous_per_minute,
                keyed_per_minute=self.config.keyed_per_minute,
                global_per_day=self.config.global_per_day,
            )
        )
        self.executor = SuperQodeA2AExecutor(controller, self.config)
        self.app = self._build_app()

    def _build_app(self) -> FastAPI:
        from contextlib import asynccontextmanager
        import os as _os
        from urllib.parse import urlsplit as _urlsplit

        from fastapi.middleware.cors import CORSMiddleware
        from starlette.responses import Response as StarletteResponse

        sdk = _a2a_sdk()
        mcp_public_url = (
            _os.environ.get("SUPERQODE_MCP_PUBLIC_URL", "").strip() or "https://mcp.superqode.dev"
        )
        acp_public_url = (
            _os.environ.get("SUPERQODE_ACP_PUBLIC_URL", "").strip() or "https://acp.superqode.dev"
        )

        hosted_mcp = None
        mcp_http_app = None
        mcp_discovery_fn = None
        MCP_PROTOCOL_VERSION = "2026-07-28"
        try:
            from superqode.mcp.hosted_server import (
                MCP_PROTOCOL_VERSION,
                create_hosted_mcp_http_app,
                create_hosted_mcp_server,
                mcp_discovery_document as mcp_discovery_fn,
            )

            allowed_hosts = [
                host
                for host in (
                    _urlsplit(self.config.url).netloc,
                    _urlsplit(mcp_public_url).netloc,
                    _urlsplit(acp_public_url).netloc,
                    "a2a.superqode.dev",
                    "mcp.superqode.dev",
                    "acp.superqode.dev",
                    "testserver",
                )
                if host
            ]
            hosted_mcp = create_hosted_mcp_server()
            mcp_http_app = create_hosted_mcp_http_app(
                hosted_mcp,
                public_url=mcp_public_url,
                allowed_hosts=list(dict.fromkeys(allowed_hosts)),
            )
        except ImportError:
            pass

        @asynccontextmanager
        async def _lifespan(_app: Any):
            if hosted_mcp is not None:
                async with hosted_mcp.session_manager.run():
                    yield
            else:
                yield

        app = sdk["FastAPI"](
            title="SuperQode A2A Server",
            version=_package_version(),
            lifespan=_lifespan,
        )
        card = _agent_card(self.controller, self.config, sdk)
        self.agent_card = card
        task_store = self._task_store_override or self._create_task_store(sdk)
        handler = sdk["DefaultRequestHandler"](
            agent_executor=self.executor,
            task_store=task_store,
            agent_card=card,
        )
        compat = self.config.legacy_v0_3

        # The 0.3 discovery filename. The SDK routes only the 1.0 name, but the
        # card still advertises a 0.3 interface and hosts from that era look
        # here first. SuperQode's own client falls back to this path too, so
        # serving it costs one route and removes a discovery failure.
        #
        # Registered before the SDK routes because those include a catch-all
        # ``Mount`` at ``/{tenant}``, which matches any single leading segment.
        # A route added afterwards is shadowed by that mount and never runs.
        @app.get("/.well-known/agent.json")
        async def legacy_agent_card() -> Any:
            return sdk["JSONResponse"](
                content=json.loads(self.agent_card_json()),
                media_type="application/json",
            )

        # Mount hosted read-only MCP 2026-07-28 (/mcp/) and ACP 1.1 (/acp).
        if mcp_http_app is not None and mcp_discovery_fn is not None:
            app.mount("/mcp", mcp_http_app)

            @app.api_route("/.well-known/mcp.json", methods=["GET", "HEAD"])
            async def well_known_mcp() -> Any:
                return sdk["JSONResponse"](
                    content=mcp_discovery_fn(mcp_public_url),
                    media_type="application/json",
                    headers={"Cache-Control": f"public, max-age={self.config.card_cache_max_age}"},
                )

        try:
            from superqode.acp.hosted_server import (
                acp_discovery_document,
                create_hosted_acp_server,
                mount_hosted_acp_http,
            )

            hosted_acp = create_hosted_acp_server()
            mount_hosted_acp_http(app, hosted_acp)

            @app.api_route("/.well-known/acp.json", methods=["GET", "HEAD"])
            async def well_known_acp() -> Any:
                return sdk["JSONResponse"](
                    content=acp_discovery_document(acp_public_url),
                    media_type="application/json",
                    headers={"Cache-Control": f"public, max-age={self.config.card_cache_max_age}"},
                )
        except ImportError:
            pass

        context_builder = _AccessContextBuilder(sdk)
        # Filter out the SDK's multi-tenant /{tenant} catch-all mount so unknown
        # paths return 404 instead of matching a synthetic tenant route.
        rest_routes = [
            route
            for route in sdk["create_rest_routes"](
                handler, enable_v0_3_compat=compat, context_builder=context_builder
            )
            if not getattr(route, "path", "").startswith("/{tenant}")
        ]
        sdk["add_a2a_routes_to_fastapi"](
            app,
            agent_card_routes=sdk["create_agent_card_routes"](card),
            jsonrpc_routes=sdk["create_jsonrpc_routes"](
                handler,
                rpc_url=self.config.jsonrpc_path,
                enable_v0_3_compat=compat,
                context_builder=context_builder,
            ),
            rest_routes=rest_routes,
        )

        @app.api_route("/health", methods=["GET", "HEAD"])
        async def health() -> dict[str, Any]:
            return {
                "status": "ok",
                "superqode_version": _package_version(),
                "supergauge_checker_version": CHECKER_VERSION,
                "supergauge_checker_commit": CHECKER_SOURCE_COMMIT,
                "supergauge_extension_enabled": self.config.supergauge_extension_enabled,
                "agent_card_version": self.config.version,
                "a2a_protocol_version": "1.0",
                "a2a_protocol_versions": ["1.0", "0.3"] if self.config.legacy_v0_3 else ["1.0"],
                "a2a_protocol_bindings": ["JSONRPC", "HTTP+JSON"],
                "mcp_protocol_version": MCP_PROTOCOL_VERSION,
                "acp_protocol_version": 1,
                "harnesses": [item.id for item in self.controller.descriptors()],
                "limits": self.limiter.snapshot(),
            }

        config = self.config
        limiter = self.limiter

        def _card_cache_headers() -> dict[str, str]:
            etag, last_modified = _card_validators(self)
            return {
                "ETag": etag,
                "Last-Modified": last_modified,
                "Cache-Control": f"public, max-age={self.config.card_cache_max_age}",
            }

        @app.middleware("http")
        async def resolve_access(request: Any, call_next: Any) -> Any:
            # Discovery and health stay open regardless of policy.  Host
            # platforms fetch the Agent Card anonymously before they hold any
            # credential, so gating it would make the agent unregistrable.
            if request.url.path in AGENT_CARD_PATHS:
                headers = _card_cache_headers()
                # Registries probe with HEAD. The SDK card routes are GET-only,
                # so HEAD would 404 through call_next. Serve GET and HEAD from
                # the same bytes the ETag is hashed from.
                if request.method in {"GET", "HEAD"}:
                    if request.headers.get("if-none-match") == headers["ETag"]:
                        return StarletteResponse(status_code=304, headers=headers)
                    body = self.agent_card_json().encode("utf-8")
                    return StarletteResponse(
                        content=b"" if request.method == "HEAD" else body,
                        status_code=200,
                        media_type="application/json",
                        headers={**headers, "Content-Length": str(len(body))},
                    )
                response = await call_next(request)
                if response.status_code == 200:
                    for name, value in headers.items():
                        response.headers[name] = value
                return response

            if request.url.path in {
                "/health",
                "/docs",
                "/openapi.json",
                "/.well-known/mcp.json",
                "/.well-known/acp.json",
            }:
                return await call_next(request)

            # Hosted MCP (/mcp/) and ACP (/acp) handle their own content types
            # and are 100% stateless read-only endpoints; still apply rate limits.
            if request.url.path in {"/mcp", "/mcp/", "/mcp/server-card", "/acp", "/acp/"}:
                decision = decide_access(
                    request.headers.get("authorization"),
                    static_token=config.bearer_token,
                    secret=config.key_secret,
                    allow_anonymous=True,
                )
                identity = request_principal(decision, request)
                limit = limiter.check(identity, decision.tier)
                if not limit.allowed:
                    return sdk["JSONResponse"](
                        status_code=429,
                        content={"detail": limit.reason},
                        headers={"Retry-After": str(limit.retry_after_seconds)},
                    )
                response = await call_next(request)
                if request.method == "POST" and "cache-control" not in response.headers:
                    response.headers["Cache-Control"] = "no-store"
                return response

            # A JSON-RPC caller that sends the wrong media type gets the
            # spec's ContentTypeNotSupportedError. Without this the body was
            # parsed anyway and the failure surfaced as ParseError (-32700),
            # which tells the caller their JSON is malformed rather than that
            # this endpoint only speaks application/json.
            unsupported = _unsupported_content_type(request, config, sdk)
            if unsupported is not None:
                return unsupported

            decision = decide_access(
                request.headers.get("authorization"),
                static_token=config.bearer_token,
                secret=config.key_secret,
                allow_anonymous=config.allow_anonymous,
            )
            if not decision.allowed:
                return sdk["JSONResponse"](
                    status_code=401,
                    content={"detail": f"Unauthorized: {decision.reason}"},
                    headers={"WWW-Authenticate": "Bearer"},
                )
            identity = request_principal(decision, request)
            limit = limiter.check(identity, decision.tier)
            if not limit.allowed:
                return sdk["JSONResponse"](
                    status_code=429,
                    content={"detail": limit.reason},
                    headers={"Retry-After": str(limit.retry_after_seconds)},
                )

            # Carried on the scope so the call-context builder, and through it
            # the executor, can see which tier is asking.
            request.state.superqode_access = decision
            request.state.superqode_identity = identity
            from .supergauge import URI as gauge_uri

            requested = {
                value.strip() for value in request.headers.get("A2A-Extensions", "").split(",")
            }
            active = config.supergauge_extension_enabled and gauge_uri in requested
            if active and request.headers.get("A2A-Version") != "1.0":
                return sdk["JSONResponse"](
                    status_code=400,
                    content={"detail": "SuperGauge extension requires A2A-Version: 1.0"},
                )
            response = await call_next(request)
            if active and response.status_code < 400:
                response.headers["A2A-Extensions"] = gauge_uri
            if request.method == "POST" and "cache-control" not in response.headers:
                response.headers["Cache-Control"] = "no-store"
            return response

        if self._task_engine is not None:
            app.router.add_event_handler("shutdown", self._task_engine.dispose)

        # Host-based root routing for mcp.superqode.dev and acp.superqode.dev,
        # plus zero-redirect POST /mcp -> /mcp/.
        app.add_middleware(_HostedSubdomainRoutingMiddleware)

        # Streaming ASGI body size cap runs before request parsing and rejects
        # oversized payloads mid-stream without buffering the full body.
        if config.max_request_bytes > 0:
            app.add_middleware(_BodySizeLimitMiddleware, max_bytes=config.max_request_bytes)

        # Outermost so OPTIONS preflight never hits auth or the SDK catch-all.
        # Browser clients, and the marketing site fetching the operational
        # card, need this; the static discovery host already sends it.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["*"],
            allow_headers=["*"],
            expose_headers=[
                "ETag",
                "Last-Modified",
                "Cache-Control",
                "Retry-After",
                "WWW-Authenticate",
                "A2A-Version",
                "A2A-Extensions",
                "MCP-Session-Id",
                "MCP-Protocol-Version",
                "Acp-Connection-Id",
                "Acp-Session-Id",
            ],
        )

        return app

    def _create_task_store(self, sdk: dict[str, Any]) -> Any:
        if self.config.task_store_path is None:
            return _BoundedInMemoryTaskStore(
                sdk["InMemoryTaskStore"](),
                max_tasks=self.config.memory_task_store_max_tasks,
                ttl_seconds=self.config.memory_task_store_ttl_seconds,
            )
        path = self.config.task_store_path.expanduser().resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        database_url = sdk["URL"].create("sqlite+aiosqlite", database=str(path))
        self._task_engine = sdk["create_async_engine"](database_url)
        try:
            return sdk["DatabaseTaskStore"](self._task_engine)
        except ImportError as exc:
            raise RuntimeError(
                "Durable A2A task storage requires the SQLite dependencies from the 'a2a' extra"
            ) from exc

    def agent_card_json(self) -> str:
        """Serialize the exact runtime Agent Card for static publication.

        This must use the SDK's own card serializer rather than a plain
        protobuf conversion.  With 0.3 compatibility enabled the SDK emits a
        hybrid card that also carries the 0.3 discovery fields (`url`,
        `preferredTransport`, `protocolVersion`), and those are the fields
        host platforms read when they only speak 0.3.  Serializing the
        protobuf directly silently drops them, so the published card would
        promise less than the running server actually serves.
        """
        from a2a.server.request_handlers.response_helpers import agent_card_to_dict

        payload = agent_card_to_dict(self.agent_card)
        return json.dumps(payload, indent=2, sort_keys=False) + "\n"

    def run(self, host: str = "127.0.0.1", port: int = 8000) -> None:
        """Run the bridge with uvicorn."""
        try:
            import uvicorn
        except ImportError as exc:  # pragma: no cover - import guard
            raise RuntimeError("Install SuperQode with the 'a2a' extra") from exc
        uvicorn.run(self.app, host=host, port=port)


async def create_a2a_server(
    agent_config: AgentConfig | None = None,
    server_url: str = "http://127.0.0.1:8000",
    runtime: str | None = None,
    *,
    spec: HarnessSpec | str | Path | None = None,
    controller: HarnessProtocolController | None = None,
    store_path: str | Path = ".superqode/a2a/store.sqlite3",
    task_store_path: str | Path | None = ".superqode/a2a/tasks.sqlite3",
    bearer_token: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    working_directory: str | Path | None = None,
    harness_skill_enabled: bool = True,
    supergauge_extension_enabled: bool = False,
    key_secret: str | None = None,
    anonymous_per_minute: int | None = None,
    keyed_per_minute: int | None = None,
    global_per_day: int | None = None,
    credit_store_path: str | Path | None = None,
    require_harness_entitlement: bool = False,
    harness_credit_cost: int = 1,
    understand_requests: bool = True,
    max_request_bytes: int | None = None,
) -> A2AServer:
    """Create an A2A server over a real HarnessSpec or supplied controller.

    ``agent_config`` remains accepted for source compatibility; its provider,
    model, and working directory become the A2A session defaults.  New callers
    should pass ``spec`` (or a preconfigured ``controller``) explicitly.
    """
    from superqode.harness import (
        CoreHarnessProtocolAdapter,
        HarnessProtocolController,
        create_harness_store,
        get_harness_template,
        load_harness_spec,
    )

    if controller is None:
        if spec is None:
            loaded_spec = get_harness_template("coding")
        elif isinstance(spec, (str, Path)):
            loaded_spec = load_harness_spec(spec)
        else:
            loaded_spec = spec
        if runtime:
            from dataclasses import replace

            loaded_spec = replace(
                loaded_spec,
                runtime=replace(loaded_spec.runtime, backend=runtime),
            )
        if require_harness_entitlement and loaded_spec.runtime.backend == "rlm":
            loaded_spec = _hosted_rlm_specialist(loaded_spec)
        adapter = CoreHarnessProtocolAdapter(loaded_spec, adapter_id="superqode")
        controller = HarnessProtocolController(
            [adapter], store=create_harness_store("sqlite", store_path)
        )

    provider = provider or (agent_config.provider if agent_config else "openai")
    model = model or (agent_config.model if agent_config else "gpt-5.4")
    working_directory = Path(
        working_directory or (agent_config.working_directory if agent_config else Path.cwd())
    )
    return A2AServer(
        controller,
        A2AServerConfig(
            url=server_url,
            provider=provider,
            model=model,
            working_directory=working_directory,
            task_store_path=Path(task_store_path) if task_store_path is not None else None,
            bearer_token=bearer_token,
            key_secret=key_secret,
            harness_skill_enabled=harness_skill_enabled,
            supergauge_extension_enabled=supergauge_extension_enabled,
            credit_store_path=Path(credit_store_path) if credit_store_path else None,
            require_harness_entitlement=require_harness_entitlement,
            harness_credit_cost=harness_credit_cost,
            understand_requests=understand_requests,
            **{
                name: value
                for name, value in (
                    ("anonymous_per_minute", anonymous_per_minute),
                    ("keyed_per_minute", keyed_per_minute),
                    ("global_per_day", global_per_day),
                    ("max_request_bytes", max_request_bytes),
                )
                if value is not None
            },
        ),
    )


def _hosted_rlm_specialist(spec):
    """The paid pilot is a bounded leaf, with no hosted recursive fan-out."""
    from dataclasses import replace
    from superqode.rlm.sandbox import RLMSandboxConfig
    from superqode.rlm.subcalls import SubcallPolicy

    sandbox = RLMSandboxConfig.from_config(
        spec.runtime.config, execution_policy=spec.execution_policy
    )
    if (
        not sandbox.isolated
        or spec.execution_policy.allow_write
        or spec.execution_policy.allow_shell
    ):
        raise ValueError(
            "Paid native RLM specialists require an isolated, read-only spec with shell disabled"
        )
    policy = SubcallPolicy.from_config(spec.runtime.config)
    config = {
        **spec.runtime.config,
        "max_depth": 0,
        "max_children": 1,
        "max_parallel": 1,
        "durable_children": False,
        "autonomous": False,
        "subcall_max_calls": min(policy.max_calls or 16, 16),
        "subcall_max_batch": min(policy.max_batch, 4),
        "subcall_max_concurrency": min(policy.max_concurrency, 2),
        "subcall_max_prompt_chars": min(policy.max_prompt_chars, 32000),
        "subcall_max_response_chars": min(policy.max_response_chars, 4000),
        "subcall_timeout": min(policy.timeout, 30),
        "a2a": {"enabled": False, "hosted_enabled": False, "max_hosted_credits": 0},
    }
    return replace(spec, runtime=replace(spec.runtime, config=config))


def _agent_card(
    controller: HarnessProtocolController, config: A2AServerConfig, sdk: dict[str, Any]
) -> Any:
    # Discovery skill text is product-facing and stable across harness templates.
    # The bound HarnessSpec still controls execution policy and runtime behavior.
    if not controller.descriptors():
        raise ValueError("A2A serving requires at least one Harness Protocol adapter")
    if not (
        config.harness_skill_enabled or config.shortlist_enabled or config.factory_skills_enabled
    ):
        raise ValueError("A2A serving requires at least one enabled skill")
    skill = sdk["AgentSkill"](
        id=config.skill_id,
        name=config.skill_name,
        description=config.skill_description,
        tags=["coding", "harness", "evaluation", "software-engineering"],
        examples=[
            "Inspect this repository and implement the requested change.",
            "Run this task through the configured SuperQode harness.",
            "Evaluate two coding-agent configurations and compare their evidence.",
        ],
        input_modes=["text/plain"],
        output_modes=["text/plain"],
    )
    skills = [skill] if config.harness_skill_enabled else []
    if config.factory_skills_enabled:
        skills.extend(
            [
                sdk["AgentSkill"](
                    id="factory-blueprint",
                    name="Software Factory Blueprint",
                    description=(
                        "Design a 7-layer, schema-validated .superqode/factory.yaml Software Factory "
                        "blueprint (Issue-to-PR default, Amp Ship-to-Main, Parallel Security + QA, or "
                        "7-Stage Full Loop) with optional separate review harness, local setup checklist, "
                        "and template evaluator scaffold ready to open as a draft in Factory Studio."
                    ),
                    tags=[
                        "software-factory",
                        "workflow",
                        "blueprint",
                        "coding",
                        "ci-cd",
                    ],
                    examples=[
                        "Design an Issue-to-PR software factory for a Python FastAPI repo with a human spec gate and a separate review harness.",
                        "Design an Amp-style Ship-to-Main software factory for a Python FastAPI repo with Claude Sonnet 4.6.",
                        "Build a parallel Security Audit + QA software factory for a TypeScript monorepo.",
                    ],
                    input_modes=["text/plain", "application/json"],
                    output_modes=["text/plain", "application/json"],
                ),
                sdk["AgentSkill"](
                    id="factory-validate",
                    name="Factory Spec Validator & Governance Audit",
                    description=(
                        "Statically validate a .superqode/factory.yaml definition across the 7 factory "
                        "layers for schema errors, stage dependency cycles, permission leaks, missing "
                        "pinned SuperGauge evaluators, and release-authority governance gaps."
                    ),
                    tags=[
                        "software-factory",
                        "validation",
                        "governance",
                        "security",
                        "supergauge",
                    ],
                    examples=[
                        "Validate this .superqode/factory.yaml for missing protected evaluators and stage cycles.",
                        "Audit my factory.yaml delivery governance before enabling direct_main shipping.",
                    ],
                    input_modes=["text/plain", "application/json"],
                    output_modes=["text/plain", "application/json"],
                ),
                sdk["AgentSkill"](
                    id="supergauge-audit",
                    name="SuperGauge Quality & Diff Integrity Audit",
                    description=(
                        f"Independent non-authorizing static audit using SuperGauge {CHECKER_SPEC_ID}: "
                        "audit a submitted Agent Quality Record (L1-L4 conformance and RFC 0005 "
                        "mechanical integrity) or inspect a unified git diff for test tampering, "
                        "CI check bypasses, credential leaks, migration hazards, and sensitive blast radius."
                    ),
                    tags=[
                        "supergauge",
                        "verification",
                        "audit",
                        "code-review",
                        "testing",
                    ],
                    examples=[
                        "Audit this unified git diff for deleted or skipped tests, CI bypasses, and merge risk.",
                        "Verify this sg/software-factory Agent Quality Record against SuperGauge L2 and RFC 0005.",
                    ],
                    input_modes=["text/plain", "application/json"],
                    output_modes=["text/plain", "application/json"],
                ),
            ]
        )
    if config.shortlist_enabled:
        skills.append(
            sdk["AgentSkill"](
                id=config.shortlist_skill_id,
                name=config.shortlist_skill_name,
                description=config.shortlist_skill_description,
                tags=["harness", "recommendation", "evaluation", "discovery"],
                examples=[
                    "Which coding agents in the catalogue are open source?",
                    "Which harness should we shortlist for a Python monorepo?",
                    "Which coding harnesses pair best with multi-stage software factories?",
                ],
                input_modes=["text/plain"],
                output_modes=["text/plain", "application/json"],
            )
        )

    kwargs: dict[str, Any] = {}
    if config.bearer_token or config.key_secret:
        # Schemes say Bearer is accepted. Requirements say it is mandatory.
        # An open deployment advertises the scheme so keyed callers know how
        # to send a credential, and omits requirements so host platforms can
        # register with no auth field.
        kwargs["security_schemes"] = {
            "bearer": sdk["SecurityScheme"](
                http_auth_security_scheme=sdk["HTTPAuthSecurityScheme"](
                    description="Bearer token issued by the SuperQode operator",
                    scheme="bearer",
                )
            )
        }
        if not config.allow_anonymous:
            kwargs["security_requirements"] = [
                sdk["SecurityRequirement"](schemes={"bearer": sdk["StringList"]()})
            ]
    # Ordered by preference; A2A clients take the first entry they understand.
    # JSONRPC leads because it is the default binding for A2A clients and the
    # binding every major host platform documents.  The 0.3 entry is what makes
    # the card registrable where only 0.3 is accepted.
    interfaces = [
        sdk["AgentInterface"](
            url=config.url,
            protocol_binding="JSONRPC",
            protocol_version="1.0",
        )
    ]
    if config.legacy_v0_3:
        interfaces.append(
            sdk["AgentInterface"](
                url=config.url,
                protocol_binding="JSONRPC",
                protocol_version="0.3",
            )
        )
    interfaces.append(
        sdk["AgentInterface"](
            url=config.url,
            protocol_binding="HTTP+JSON",
            protocol_version="1.0",
        )
    )
    return sdk["AgentCard"](
        name=config.name,
        description=config.description,
        supported_interfaces=interfaces,
        provider=sdk["AgentProvider"](
            organization="Superagentic AI",
            url="https://super-agentic.ai",
        ),
        version=config.version,
        documentation_url=config.documentation_url,
        icon_url=config.icon_url,
        capabilities=sdk["AgentCapabilities"](
            streaming=config.streaming,
            push_notifications=config.push_notifications,
            extensions=[sdk["AgentExtension"](**supergauge_declaration())]
            if config.supergauge_extension_enabled
            else [],
        ),
        default_input_modes=["text/plain", "application/json"],
        default_output_modes=["text/plain", "application/json"],
        skills=skills,
        **kwargs,
    )


def _AccessContextBuilder(sdk: dict[str, Any]) -> Any:
    """Build a call-context builder that carries the access decision through.

    The middleware has already decided who is calling; this copies that onto
    the SDK's own call context so the executor sees it without reaching for
    the raw request.
    """
    base = sdk["DefaultServerCallContextBuilder"]

    class _Builder(base):  # type: ignore[misc, valid-type]
        def build(self, request: Any) -> Any:
            context = super().build(request)
            decision = getattr(request.state, "superqode_access", None)
            identity = str(getattr(request.state, "superqode_identity", "") or "").strip()
            if isinstance(decision, AccessDecision):
                context.state.update(decision.to_state())
            if not identity and isinstance(decision, AccessDecision):
                identity = request_principal(decision, request)
            if identity:
                context.state["identity"] = identity
                authenticated = bool(
                    isinstance(decision, AccessDecision) and not decision.anonymous
                )
                context.user = SuperQodeA2AUser(identity, authenticated=authenticated)
            return context

    return _Builder()


def caller_tier(context: Any) -> str:
    """Return the tier of the caller behind an executor context."""
    call_context = getattr(context, "call_context", None)
    state = getattr(call_context, "state", None) or {}
    return str(state.get("tier") or ANONYMOUS_TIER)


def _requested_skill(context: Any) -> str:
    """Read an explicitly requested skill id from a request.

    A2A carries no skill routing field, so callers name the skill in metadata.
    ``RequestContext.metadata`` exposes the request-level metadata only, and a
    client may just as reasonably attach it to the message, so both are read.
    """
    sources: list[dict[str, Any]] = []
    request_metadata = getattr(context, "metadata", None)
    if isinstance(request_metadata, dict):
        sources.append(request_metadata)

    message = getattr(context, "message", None)
    message_metadata = getattr(message, "metadata", None)
    if message_metadata is not None:
        try:
            sources.append(sdk_message_to_dict(message_metadata))
        except Exception:  # pragma: no cover - defensive, metadata is optional
            pass

    for source in sources:
        value = source.get("superqodeSkill") or source.get("superqode_skill") or source.get("skill")
        if value:
            return str(value).strip()
    return ""


def _request_metadata(context):
    result = dict(getattr(context, "metadata", None) or {})
    message = getattr(context, "message", None)
    metadata = getattr(message, "metadata", None)
    if metadata is not None:
        result.update(sdk_message_to_dict(metadata))
    return result


def _required_id(value: str | None, label: str) -> str:
    if not value:
        raise ValueError(f"A2A request did not provide a {label} id")
    return value


def _try_parse_json_dict(text: str) -> dict[str, Any] | None:
    stripped = text.strip()
    if not (stripped.startswith("{") and stripped.endswith("}")):
        return None
    try:
        parsed = json.loads(stripped)
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _restore_protobuf_ints(value: Any) -> Any:
    """Restore whole-number floats produced by protobuf ``Value`` back to ``int``."""
    import math

    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        if math.isfinite(value) and value.is_integer():
            return int(value)
        return value
    if isinstance(value, dict):
        return {k: _restore_protobuf_ints(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_restore_protobuf_ints(item) for item in value]
    return value


class _HostedSubdomainRoutingMiddleware:
    """Zero-redirect path normalization for hosted MCP (/mcp/) and ACP (/acp).

    - ``POST /mcp`` -> ``/mcp/`` (avoids 307 redirect on Streamable HTTP clients)
    - ``Host: mcp.*`` + ``/`` -> ``/mcp/``
    - ``Host: acp.*`` + ``/`` -> ``/acp``
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") == "http":
            path = scope.get("path", "")
            host = ""
            for raw_key, raw_val in scope.get("headers") or ():
                if raw_key.lower() == b"host":
                    host = raw_val.decode("latin-1", errors="ignore").split(":", 1)[0].lower()
                    break
            if path == "/mcp":
                scope = dict(scope, path="/mcp/", raw_path=b"/mcp/")
            elif path == "/" and host.startswith("mcp."):
                scope = dict(scope, path="/mcp/", raw_path=b"/mcp/")
            elif path == "/" and host.startswith("acp."):
                scope = dict(scope, path="/acp", raw_path=b"/acp")
        await self.app(scope, receive, send)


class _BodySizeLimitMiddleware:
    """Pure ASGI middleware that rejects oversized bodies while streaming chunks."""

    def __init__(self, app: Any, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if (
            self.max_bytes <= 0
            or scope.get("type") != "http"
            or scope.get("method") not in {"POST", "PUT", "PATCH"}
        ):
            await self.app(scope, receive, send)
            return

        for raw_key, raw_val in scope.get("headers") or ():
            if raw_key.lower() == b"content-length":
                try:
                    if int(raw_val) > self.max_bytes:
                        await self._send_413(send)
                        return
                except ValueError:
                    pass

        buffer = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(buffer) + len(chunk) > self.max_bytes:
                await self._send_413(send)
                return
            buffer.extend(chunk)
            if not message.get("more_body", False):
                break

        # Validate the size before entering the SDK so its request error
        # handlers cannot turn a rejected upload into a protocol parse error.
        body: bytes | None = bytes(buffer)
        del buffer

        async def receive_body() -> Any:
            nonlocal body
            if body is None:
                return await receive()
            message = {"type": "http.request", "body": body, "more_body": False}
            body = None
            return message

        await self.app(scope, receive_body, send)

    async def _send_413(self, send: Any) -> None:
        payload = json.dumps(
            {"detail": f"Request body exceeds maximum size of {self.max_bytes} bytes"}
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(payload)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": payload, "more_body": False})


def _extract_request_input(context: Any) -> str:
    """Extract text AND native JSON DataPart payloads from an A2A message.

    ``context.get_user_input()`` in ``a2a-sdk`` only concatenates ``TextPart``
    entries. Callers following the Agent Card's ``application/json`` input mode
    may send a native ``DataPart`` (e.g. ``{"diff": "..."}`` or an AQR object).
    Reading both keeps text and structured JSON inputs consistent over the wire.
    """
    text_input = str(context.get_user_input() or "").strip()
    message = getattr(context, "message", None)
    parts = getattr(message, "parts", None) or []
    data_chunks: list[str] = []
    for part in parts:
        try:
            as_dict = sdk_message_to_dict(part)
        except Exception:
            continue
        if "data" in as_dict and as_dict["data"] is not None:
            normalized = _restore_protobuf_ints(as_dict["data"])
            data_chunks.append(json.dumps(normalized, ensure_ascii=False))
    if data_chunks and not text_input:
        return "\n".join(data_chunks)
    if data_chunks and text_input:
        # Preserve explicit structured payload when a caller sends a short prose
        # instruction alongside a JSON DataPart.
        if len(data_chunks) == 1 and _try_parse_json_dict(data_chunks[0]) is not None:
            return data_chunks[0]
        return text_input + "\n" + "\n".join(data_chunks)
    return text_input


def _json_data_part(sdk: dict[str, Any], payload: dict[str, Any]) -> Any:
    """Build an official A2A ``Part`` carrying a structured JSON ``data`` value."""
    from google.protobuf import json_format, struct_pb2

    value = struct_pb2.Value()
    json_format.ParseDict(payload, value)
    return sdk["Part"](data=value, media_type="application/json")


class _BoundedInMemoryTaskStore:
    """LRU + TTL retention cap around ``InMemoryTaskStore`` for stateless hosts.

    Keeps per-process memory bounded when ``--no-task-store`` is used on
    ephemeral hosts like Cloud Run.
    """

    def __init__(
        self,
        inner: Any,
        *,
        max_tasks: int = 500,
        ttl_seconds: float = 900.0,
    ) -> None:
        from collections import OrderedDict

        self._inner = inner
        self._max_tasks = max(1, int(max_tasks))
        self._ttl_seconds = float(ttl_seconds)
        self._entries: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = asyncio.Lock()

    async def _prune(self, now: float) -> None:
        expired = [
            (tid, ctx)
            for tid, (ts, ctx) in list(self._entries.items())
            if now - ts > self._ttl_seconds
        ]
        for tid, ctx in expired:
            self._entries.pop(tid, None)
            try:
                await self._inner.delete(tid, ctx)
            except Exception:
                pass
        while len(self._entries) > self._max_tasks:
            tid, (_, ctx) = self._entries.popitem(last=False)
            try:
                await self._inner.delete(tid, ctx)
            except Exception:
                pass

    async def save(self, task: Any, context: Any) -> None:
        import time

        now = time.monotonic()
        async with self._lock:
            await self._inner.save(task, context)
            task_id = str(getattr(task, "id", "") or "")
            if task_id:
                self._entries[task_id] = (now, context)
                self._entries.move_to_end(task_id)
            await self._prune(now)

    async def get(self, task_id: str, context: Any) -> Any:
        import time

        now = time.monotonic()
        async with self._lock:
            await self._prune(now)
            if task_id in self._entries:
                self._entries.move_to_end(task_id)
            return await self._inner.get(task_id, context)

    async def list(self, params: Any, context: Any) -> Any:
        import time

        async with self._lock:
            await self._prune(time.monotonic())
            return await self._inner.list(params, context)

    async def delete(self, task_id: str, context: Any) -> None:
        async with self._lock:
            self._entries.pop(task_id, None)
            await self._inner.delete(task_id, context)


def sdk_message_to_dict(message: Any) -> dict[str, Any]:
    """Convert an official A2A protobuf message to its JSON wire shape."""
    from google.protobuf.json_format import MessageToDict

    return MessageToDict(message)


def _a2a_sdk() -> dict[str, Any]:
    try:
        from a2a.server.request_handlers import DefaultRequestHandler
        from a2a.server.routes import (
            add_a2a_routes_to_fastapi,
            create_agent_card_routes,
            create_jsonrpc_routes,
            create_rest_routes,
        )
        from a2a.server.routes.common import DefaultServerCallContextBuilder
        from a2a.server.tasks import DatabaseTaskStore, InMemoryTaskStore, TaskUpdater
        from a2a.types import (
            AgentCapabilities,
            AgentExtension,
            AgentCard,
            AgentInterface,
            AgentProvider,
            AgentSkill,
            HTTPAuthSecurityScheme,
            Part,
            SecurityRequirement,
            SecurityScheme,
            StringList,
            Task,
            TaskState,
            TaskStatus,
        )
        from fastapi import FastAPI
        from fastapi.responses import JSONResponse
        from sqlalchemy.engine import URL
        from sqlalchemy.ext.asyncio import create_async_engine
    except ImportError as exc:  # pragma: no cover - import guard
        raise RuntimeError(
            "A2A support requires the optional dependency: pip install 'superqode[a2a]'"
        ) from exc
    return locals()
