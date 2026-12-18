"""
Agent Loop - Minimal, Transparent Execution.

The simplest possible agent loop:
1. Send messages + tools to model
2. If model calls tools, execute them
3. Add results to messages
4. Repeat until model responds with text only

NO:
- Complex state management
- Hidden context injection
- Automatic retries with modified prompts
- "Smart" error recovery

YES:
- Transparent execution
- Raw model behavior
- Fair comparison between models

Performance optimizations:
- Tool definitions cached at init (not rebuilt each iteration)
- Message conversion cached with hash-based lookup
- Parallel tool execution support
"""

import asyncio
import json
import os
import re
import uuid
from dataclasses import dataclass, field, replace
from functools import lru_cache
from . import background_compaction
from pathlib import Path
from typing import Any, AsyncIterator, Awaitable, Callable, Dict, List, Optional, Tuple

from ..tools.base import Tool, ToolContext, ToolRegistry, ToolResult
from ..tools.permissions import Permission, PermissionConfig, PermissionManager
from ..providers.gateway.base import (
    AuthenticationError,
    GatewayInterface,
    InvalidRequestError,
    Message,
    ModelNotFoundError,
    RateLimitError,
    ToolDefinition,
)
from .system_prompts import (
    SystemPromptLevel,
    get_system_prompt,
    get_job_description_prompt,
    get_provider_prompt,
)
from .session_manager import SessionManager, SessionMessage
from .loop_policy import NativeLoopPolicy, workbench_loop_policy
from ..providers.profiles import resolve_model_profile, run_pre_init_once


# Module-level cache for system prompts
@lru_cache(maxsize=32)
def _cached_system_prompt(
    level: SystemPromptLevel,
    working_directory: str,
    custom_prompt: str | None,
    job_description: str | None,
    provider: str | None = None,
    model: str | None = None,
) -> str:
    """Cached system prompt builder.

    At MINIMAL (the default) we substitute a provider/model-tuned prompt
    when one exists  -  e.g. DeepSeek V4 Flash gets a terse DS4-specific
    prompt instead of the generic one-liner. Higher levels keep the user's
    explicit choice intact.
    """
    tuned = get_provider_prompt(provider, model) if level == SystemPromptLevel.MINIMAL else ""
    if tuned:
        prompt = tuned
        if working_directory:
            prompt += f"\n\nWorking directory: {working_directory}"
    else:
        prompt = get_system_prompt(level=level, working_directory=Path(working_directory))
    # Make "which model are you using?" answerable without tools.
    if provider and model and level != SystemPromptLevel.NONE:
        display_model = model
        if provider == "grok-cli":
            prompt += (
                f"\n\nYou are SuperQode's coding harness (not Grok Build ACP). "
                f"Connected via Grok subscription as model `{display_model}` "
                f"(provider `grok-cli`). Answer identity questions from this fact; "
                f"do not invent a different model name."
            )
        else:
            prompt += (
                f"\n\nYou are SuperQode's coding harness. "
                f"Active model: `{provider}/{display_model}`. "
                f"Answer identity questions from this fact."
            )
    try:
        from ..skills import load_project_instructions

        project_instructions = load_project_instructions(working_directory)
        if project_instructions:
            prompt += "\n\n# Project Instructions\n\n" + project_instructions
    except Exception:
        pass
    if custom_prompt:
        prompt += f"\n\n{custom_prompt}"
    if job_description:
        # Apple's small context must not advertise the generic workbench's
        # search/shell tools or require a long summary for every focused task.
        prompt += (
            "\n\n" + job_description
            if provider == "apple-foundation"
            else get_job_description_prompt(job_description)
        )
    profile = resolve_model_profile(provider, model)
    if profile.system_prompt_suffix:
        prompt += "\n\n" + profile.system_prompt_suffix
    return prompt


def _content_for_counting(content: Any) -> str:
    """Token-estimation text for message content.

    Multimodal list content (text + image parts) must not be str()'d for
    counting - a 4MB image data URL would register as ~1M tokens and stampede
    compaction. Text parts count normally; each image part is charged a flat
    ~1000-token equivalent.
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        pieces: List[str] = []
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                pieces.append(str(part.get("text", "")))
            else:
                pieces.append("x" * 4000)  # ~1000-token flat charge per image part
        return "\n".join(pieces)
    return str(content)


def _make_hashable(value: Any) -> Any:
    """Convert a value to a hashable type for use in tuples/dict keys.

    Converts dicts to tuples, lists to tuples, and handles nested structures.
    """
    if isinstance(value, dict):
        # Convert dict to sorted tuple of (key, hashable_value) pairs
        return tuple(sorted((k, _make_hashable(v)) for k, v in value.items()))
    elif isinstance(value, list):
        # Convert list to tuple
        return tuple(_make_hashable(item) for item in value)
    elif isinstance(value, (str, int, float, bool, type(None))):
        # Already hashable
        return value
    else:
        # For other types (objects, etc.), convert to string representation
        # This is safe because we only need unique identification, not exact equality
        return str(value)


def _message_to_tuple(m: "AgentMessage") -> Tuple:
    """Convert message to hashable tuple for caching."""
    if m.tool_calls:
        # Handle tool calls that might be dicts or objects (from LiteLLM)
        tool_calls_list = []
        for tc in m.tool_calls:
            if isinstance(tc, dict):
                # Already a dict - convert to hashable representation
                # Use _make_hashable to handle nested dicts (like function field)
                tool_calls_list.append(_make_hashable(tc))
            else:
                # Object (e.g., ChatCompletionDeltaToolCall) - convert to dict representation
                # Extract key fields that make tool calls unique
                tc_dict = {}
                if hasattr(tc, "id"):
                    tc_dict["id"] = getattr(tc, "id", None)
                if hasattr(tc, "function"):
                    func = getattr(tc, "function", None)
                    if func:
                        if isinstance(func, dict):
                            func_dict = func
                        else:
                            func_dict = {}
                            if hasattr(func, "name"):
                                func_dict["name"] = getattr(func, "name", None)
                            if hasattr(func, "arguments"):
                                func_dict["arguments"] = getattr(func, "arguments", None)
                        tc_dict["function"] = func_dict
                elif hasattr(tc, "get"):
                    # Might be a dict-like object
                    tc_dict = dict(tc) if hasattr(tc, "__iter__") and hasattr(tc, "keys") else {}
                # Convert to hashable representation
                tool_calls_list.append(_make_hashable(tc_dict))
        tool_calls_tuple = tuple(tool_calls_list)
    else:
        tool_calls_tuple = None
    # content may be a multimodal list (text + image parts) - make it hashable.
    content = m.content if isinstance(m.content, str) else _make_hashable(m.content)
    return (m.role, content, tool_calls_tuple, m.tool_call_id, m.name, m.reasoning_content)


class _StreamedToolCalls:
    """Merge streamed tool-call deltas into whole calls.

    OpenAI-style streams send a tool call's ``name`` and ``id`` in its first
    delta only; every delta after that carries an ``index`` and one slice of
    the arguments JSON. Providers differ in how finely they slice: Ollama and
    Gemini emit a finished call in a single delta, while llama.cpp splits one
    call across seven. Grouping by ``index`` handles both, since a whole call
    simply opens a slot nothing else appends to.

    A delta with neither ``index`` nor ``id`` is passed through untouched, so
    a provider that streams some other way keeps the previous behaviour rather
    than having unrelated calls merged together.
    """

    def __init__(self) -> None:
        self._calls: List[Any] = []
        self._slots: Dict[Any, Dict[str, Any]] = {}

    def add(self, deltas: Any) -> None:
        """Fold one chunk's tool calls into the accumulated set."""
        for tc in deltas or []:
            if not isinstance(tc, dict):
                self._calls.append(tc)
                continue
            # index may legitimately be 0, so test for absence, not falsiness.
            key = tc.get("index")
            if key is None:
                key = tc.get("id")
            if key is None:
                self._calls.append(dict(tc))
                continue
            slot = self._slots.get(key)
            if slot is None:
                slot = dict(tc)
                slot["function"] = dict(tc.get("function") or {})
                self._slots[key] = slot
                self._calls.append(slot)
                continue
            self._merge(slot, tc)

    @staticmethod
    def _merge(slot: Dict[str, Any], tc: Dict[str, Any]) -> None:
        """Append a continuation delta onto the call it belongs to."""
        function = slot.setdefault("function", {})
        incoming = tc.get("function") or {}
        if incoming.get("name") and not function.get("name"):
            function["name"] = incoming["name"]
        fragment = incoming.get("arguments")
        if fragment:
            function["arguments"] = (function.get("arguments") or "") + fragment
        if tc.get("id") and not slot.get("id"):
            slot["id"] = tc["id"]

    def finalize(self) -> List[Any]:
        """Return the completed calls, with empty arguments as valid JSON."""
        for slot in self._slots.values():
            function = slot.get("function")
            if isinstance(function, dict) and not function.get("arguments"):
                function["arguments"] = "{}"
        return self._calls


def _code_intent_keyword_re() -> re.Pattern[str]:
    """Word-boundary code intent (``coding`` must not match ``code``)."""
    return re.compile(
        r"\b("
        r"file|files|code|function|functions|class|classes|read|write|edit|"
        r"project|repo|repository|readme|codebase"
        r")\b"
    )


def _is_simple_conversational_query(message: str) -> bool:
    """Detect if a query is simple/conversational and doesn't need tools.

    Simple queries are greetings, social openers, or questions about the
    active model/runtime that never require repository inspection.

    This is conservative - only returns True for very obvious cases.
    """
    # Strip trailing punctuation so "How are you?" / "thanks!" match cleanly.
    message_lower = message.lower().strip().rstrip("?!. ")
    code_keyword_re = _code_intent_keyword_re()

    # Greetings and small talk - no tools, no repo context needed. Keeping these
    # off the tool path is what makes a quick "how are you" feel instant on a
    # local model (no multi-KB tool-schema prefill).
    greetings = {
        "hi",
        "hello",
        "hey",
        "yo",
        "howdy",
        "hiya",
        "sup",
        "wassup",
        "how are you",
        "how are you doing",
        "how r u",
        "how are u",
        "how ya doing",
        "how's it going",
        "hows it going",
        "how is it going",
        "how's everything",
        "hows everything",
        "how have you been",
        "what's up",
        "whats up",
        "what is up",
        "good morning",
        "good afternoon",
        "good evening",
        "good day",
        "thanks",
        "thank you",
        "thx",
        "ty",
        "thanks!",
        "cheers",
        "ok",
        "okay",
        "cool",
        "nice",
        "great",
        "awesome",
        "gotcha",
        # Common multi-word greetings that previously fell through to the
        # full coding path (tools + explore-the-repo system prompt).
        "hello there",
        "hi there",
        "hey there",
        "hello hello",
        "hi hi",
        "hello friend",
        "hi friend",
        "hello everyone",
        "good to meet you",
        "nice to meet you",
        "pleased to meet you",
    }
    if message_lower in greetings:
        return True

    # Short social openers: "Hello!", "Hi there", "Hey, how are you?"
    # Keep this tight  -  "hello please refactor the auth module" is a task.
    words = message_lower.split()
    if words:
        opener = words[0].rstrip(",!;:")
        if opener in ("hi", "hello", "hey", "howdy", "yo", "sup", "hiya", "greetings"):
            rest = " ".join(words[1:])
            social_rest = re.fullmatch(
                r"(there|friend|everyone|all|folks|team)?"
                r"([,!]?\s*(how are you( doing)?|how('s| is|s) it going|"
                r"what('s| is|s) up|how have you been)?)?",
                rest,
            )
            if social_rest is not None and not code_keyword_re.search(message_lower):
                return True
            # Bare multi-word still short: "hello hello", "hi hi"
            if len(words) <= 2 and not code_keyword_re.search(message_lower):
                if all(w.rstrip(",!;:") in ("hi", "hello", "hey", "there") for w in words):
                    return True

    # Session/model identity  -  answer from system context, never need tools.
    # (Substring "code" must not match "coding model".)
    identity_patterns = [
        r"^(what|which) (coding |ai |llm )?(model|version)\b.*$",
        r"^(what|which) model (are you|do you|is this|is)\b.*$",
        r"^(who|what) are you\b.*$",
        r"^what (provider|backend|runtime) (are you|is this|am i)\b.*$",
        r"^(tell me about|introduce) yourself\b.*$",
    ]
    for pattern in identity_patterns:
        # Keyword guard: "which model file defines the user class" is a code
        # question, not an identity question.
        if re.match(pattern, message_lower) and not code_keyword_re.search(message_lower):
            return True

    # Do not infer that open-ended questions are general knowledge. Prompts such
    # as "Which tests are failing?" and "Where is authentication implemented?"
    # need repository tools even though they contain no obvious code keyword.
    # Ambiguous questions deliberately stay on the normal tool-capable path.
    return False


def _is_malformed_tool_call_response(response_content: str, tool_calls: List[Dict]) -> bool:
    """Detect if tool calls look malformed (model trying to return JSON instead of proper tool calls).

    Some local models return JSON in content when they should return proper tool calls,
    or return tool calls for simple queries that don't need tools.
    """
    if not tool_calls:
        return False

    # Check if content looks like JSON (common with local models)
    content = (response_content or "").strip()
    if content.startswith("{") and content.endswith("}"):
        try:
            parsed = json.loads(content)
            # If it's a dict with keys like "function", "arguments", "input", "tool" - likely malformed
            if isinstance(parsed, dict) and any(
                key in parsed for key in ["function", "arguments", "input", "tool"]
            ):
                return True
            # Also check if content has answer-like fields (message, content, text, response)
            # This suggests the model returned JSON with the answer instead of tool calls
            if isinstance(parsed, dict) and any(
                key in parsed for key in ["message", "content", "text", "response"]
            ):
                # If we have tool calls but content has answer fields, it's likely malformed
                # (model should either return tool calls OR text, not both in JSON)
                return True
        except json.JSONDecodeError:
            pass

    # Check if tool calls have suspicious structure
    for tool_call in tool_calls:
        func = tool_call.get("function", {})
        if not isinstance(func, dict):
            return True
        if "name" not in func:
            return True
        # If arguments is a string that's not valid JSON, might be malformed
        args = func.get("arguments", "{}")
        if isinstance(args, str):
            try:
                json.loads(args)
            except json.JSONDecodeError:
                # Arguments should be valid JSON
                return True

    return False


def _model_supports_tools(provider: str, model: str) -> bool:
    """Return whether a provider/model should receive tool definitions.

    Resolution order is runtime first, name last. A local runtime that states
    a model's capabilities is believed; only an explicit denial withholds
    tools. Name-based detection cannot know about models released after it was
    written, so it is never allowed to veto: an unrecognised local model is
    sent tools and permitted to fail loudly, rather than being silently
    downgraded to a model that narrates commands instead of running them.
    """
    try:
        from ..providers.local.capabilities import declared_tool_support

        declared = declared_tool_support(provider, model)
        if declared is not None:
            return declared
    except Exception:
        pass

    try:
        from ..providers.models import MODEL_REGISTRY

        model_info = MODEL_REGISTRY.get(provider, {}).get(model)
        if model_info is not None:
            return bool(model_info.supports_tools)
    except Exception:
        pass

    # Unknown local model: default to sending tools. A false negative here is
    # invisible and breaks agentic coding outright; a false positive surfaces
    # as an error from the server, which is diagnosable.
    if _is_local_provider(provider):
        return True

    try:
        from ..providers.local.base import likely_supports_tools

        return likely_supports_tools(model)
    except Exception:
        return False


def _is_local_provider(provider: str) -> bool:
    """True when ``provider`` is a locally hosted runtime."""
    try:
        from ..providers.registry import PROVIDERS, ProviderCategory

        provider_def = PROVIDERS.get(provider)
        return bool(provider_def and provider_def.category == ProviderCategory.LOCAL)
    except Exception:
        return False


def _ds4_should_send_tools() -> bool:
    """Return whether DS4 should receive tools for this session.

    DS4 reuses a KV-cache checkpoint based on the *rendered byte prefix* of
    every request. Adding or dropping tool definitions between turns changes
    the prefix and invalidates the cache, forcing an expensive re-prefill.
    The decision is therefore made once per session via env, not per turn.

    Set ``SUPERQODE_DS4_TOOL_MODE=never`` (or off/0/false) to disable tools
    for the whole session; default is to keep tools on so the rendered
    prefix is byte-stable.
    """
    mode = os.getenv("SUPERQODE_DS4_TOOL_MODE", "always").strip().lower()
    return mode not in {"never", "none", "off", "0", "false"}


def _should_send_tools(provider: str, model: str, user_message: str, tool_defs: List[Any]) -> bool:
    """Decide whether to pass tools to the model for this turn."""
    if not tool_defs:
        return False

    # For DS4, the decision is session-level (see _ds4_should_send_tools).
    # Do not inspect the user message  -  flipping tools mid-session
    # invalidates DS4's rendered-prefix KV cache.
    if provider == "ds4":
        return _ds4_should_send_tools()

    if _is_simple_conversational_query(user_message):
        return False

    if _is_local_provider(provider):
        return _model_supports_tools(provider, model)
    return True


def _is_ds4_provider(provider: str) -> bool:
    text = (provider or "").lower()
    return "ds4" in text or "dwarfstar" in text


def _looks_like_unexecuted_tool_intent(content: str) -> bool:
    """Detect narration where a model says it will inspect files but emits no tool call."""
    if not content:
        return False

    text = content.lower()
    intent_markers = [
        "let me start by",
        "let me list",
        "i'll list",
        "i will list",
        "i'll read",
        "i will read",
        "i'll inspect",
        "i will inspect",
        "i'll examine",
        "i will examine",
        "let me inspect",
        "let me examine",
        "start by listing",
        "start by reading",
    ]
    tool_targets = [
        "file",
        "files",
        "directory",
        "directories",
        "repo",
        "repository",
        "readme",
        "codebase",
        "project",
    ]
    return any(marker in text for marker in intent_markers) and any(
        target in text for target in tool_targets
    )


def _normalize_peer_agent_name(value: str) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", (value or "").strip().lower()).strip("_")


@dataclass
class AgentConfig:
    """Configuration for the agent loop.

    Designed for transparency - every setting is explicit.
    """

    # Model settings
    provider: str
    model: str

    # System prompt level (default: minimal for fair testing)
    system_prompt_level: SystemPromptLevel = SystemPromptLevel.MINIMAL

    # Optional custom system prompt (appended to level prompt)
    custom_system_prompt: Optional[str] = None

    # Optional job description (role context)
    job_description: Optional[str] = None

    # Working directory
    working_directory: Path = field(default_factory=Path.cwd)

    # Tool settings
    tools_enabled: bool = True

    # Native harness behavior. The workbench policy preserves historical
    # defaults; the core harness supplies a lean policy explicitly.
    loop_policy: NativeLoopPolicy = field(default_factory=workbench_loop_policy)
    harness_id: str = "workbench"
    harness_source: str = "built-in"
    harness_digest: str = ""
    tool_contract_version: str = "workbench-v1"

    # Execution settings
    # 0 or negative => unlimited (no cap). Positive => safety cap.
    # Aligned with fast-agent semantics where the loop runs until the model
    # stops emitting tool calls or the user cancels.
    max_iterations: int = 0  # 0 means unlimited
    require_confirmation: bool = False  # Ask before tool execution

    # Model parameters (passed through to gateway)
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    reasoning_effort: Optional[str] = None

    # Plan mode - analyze without executing tools
    plan_mode: bool = False

    # Doom-loop guard: block the Nth consecutive identical tool call and feed
    # corrective guidance back to the model; abort the run if it immediately
    # repeats the same call anyway. 0 disables. Local models are the main
    # beneficiaries - they get stuck re-issuing the same failing call.
    doom_loop_threshold: int = 3

    # When the model's output is cut at the max-token limit
    # (finish_reason == "length"), automatically ask it to continue from where
    # it stopped, up to this many times per run. 0 disables.
    max_auto_continues: int = 2

    # Rubric self-grading: when set, a separate grader call judges the final
    # answer against this rubric; "needs_revision" feedback re-enters the loop
    # (at most max_rubric_rounds times). None disables.
    rubric: Optional[str] = None
    max_rubric_rounds: int = 2

    # How tool calls reach the model. None/"native" uses the provider's tool
    # channel (today's behavior; "compact-json"/"strict-json" are argument
    # style hints for native calls). "prompt" renders tool schemas into the
    # system prompt and parses <tool_call>{...}</tool_call> blocks from the
    # response text - for local models with no native tool-calling head.
    tool_call_format: Optional[str] = None

    # Auto summarization / context compaction.
    # Compaction is now ADAPTIVE and on by default (opt out with
    # SUPERQODE_AUTO_COMPACT=0). The threshold and kept-recent window are derived
    # from the model's real context window so small local models don't overflow
    # and large models aren't compacted prematurely.
    enable_summarization: bool = False  # legacy explicit opt-in (still honored)
    max_context_tokens: int = 8000  # fallback only when the model window is unknown
    context_window: int = 0  # the model's real window; 0 => auto-detect from model info
    compaction_reserve_tokens: int = 0  # 0 => auto (~15% of window, capped at 16k)
    keep_recent_tokens: int = 0  # 0 => auto (~40% of window, capped at 24k)

    # Session persistence (JSONL)
    enable_session_storage: bool = False
    session_storage_dir: str = ".superqode/sessions"
    session_id: Optional[str] = None
    session_history_limit: int = 20

    # HarnessKernel context, populated only for harness-backed builtin runs.
    harness_store: Optional[Any] = None
    harness_spec: Optional[Any] = None
    harness_run_id: str = ""
    harness_root_run_id: str = ""
    harness_runtime: str = ""
    harness_sandbox_backend: str = "local"
    harness_delegation_depth: int = 0

    # Opt-in System One tool gate. None means "read from harness_spec / env".
    systemone: Optional[Any] = None


@dataclass
class AgentMessage:
    """A message in the agent conversation."""

    role: str  # "user", "assistant", "tool"
    content: str | list[dict]
    tool_calls: Optional[List[Dict]] = None
    tool_call_id: Optional[str] = None
    name: Optional[str] = None  # Tool name for tool messages
    reasoning_content: Optional[str] = None


def repair_dangling_tool_calls(messages: List["AgentMessage"]) -> List["AgentMessage"]:
    """Ensure every assistant tool_call is followed by a tool result.

    A *dangling* tool_call is one an assistant requested that never got a result
     -  caused by an interrupted/cancelled run, an approval pause, a malformed or
    truncated tool call (common with small local models), or a resumed session
    that ended mid-call. Providers reject such a history ("tool_calls must be
    followed by tool results"), so we synthesize a short result for each
    unanswered call, keeping the conversation valid and letting the agent
    recover gracefully.

    Matching prefers ``tool_call_id`` but falls back to positional order, since
    resumed tool messages may not carry ids. Returns a new list; the input is
    not mutated. Idempotent  -  re-running it adds nothing new.
    """
    if not messages:
        return messages

    out: List["AgentMessage"] = []
    i, n = 0, len(messages)
    while i < n:
        msg = messages[i]
        if msg.role == "tool":
            # A bounded history/compacted tail can begin after its assistant
            # call was removed. Keep the output as context, never as an orphan
            # protocol tool message that a strict provider will reject.
            out.append(replace(msg, role="user", tool_call_id=None, name=None))
            i += 1
            continue
        out.append(msg)
        tool_calls = msg.tool_calls if msg.role == "assistant" else None
        if not tool_calls:
            i += 1
            continue

        # Collect the consecutive tool-result messages that follow this call.
        j = i + 1
        following: List["AgentMessage"] = []
        while j < n and messages[j].role == "tool":
            following.append(messages[j])
            j += 1
        # Give incomplete assistant call records IDs without mutating the
        # stored history, and use the same IDs for their repaired results.
        tool_calls = [
            tc
            if isinstance(tc.get("id"), str) and tc["id"].strip()
            else dict(tc, id=str(uuid.uuid4()))
            for tc in tool_calls
        ]
        if tool_calls != msg.tool_calls:
            out[-1] = replace(msg, tool_calls=tool_calls)
        answered_ids = {
            m.tool_call_id
            for m in following
            if isinstance(m.tool_call_id, str) and m.tool_call_id.strip()
        }
        remaining = [tc for tc in tool_calls if tc["id"] not in answered_ids]
        call_ids = {tc["id"] for tc in tool_calls}
        seen = set()
        orphaned = []
        for result in following:
            identifier = result.tool_call_id
            if not isinstance(identifier, str) or not identifier.strip():
                matches = [
                    tc for tc in remaining if (tc.get("function") or {}).get("name") == result.name
                ]
                call = matches[0] if matches else (remaining[0] if remaining else None)
                if call is not None:
                    remaining.remove(call)
                    result = replace(result, tool_call_id=call["id"])
                    identifier = call["id"]
            if isinstance(identifier, str) and identifier in call_ids and identifier not in seen:
                out.append(result)
                seen.add(identifier)
            else:
                orphaned.append(replace(result, role="user", tool_call_id=None, name=None))
        unanswered = [tc for tc in tool_calls if tc["id"] not in seen]

        for tc in unanswered:
            tc_id = tc.get("id") or str(uuid.uuid4())
            name = (tc.get("function") or {}).get("name") or tc.get("name") or "unknown"
            out.append(
                AgentMessage(
                    role="tool",
                    content=(
                        f"[Tool call '{name}' did not complete - it was interrupted, "
                        "cancelled, or its arguments were malformed/truncated. "
                        "Continue without its result.]"
                    ),
                    tool_call_id=tc_id,
                    name=name,
                )
            )
        out.extend(orphaned)
        i = j
    return out


@dataclass
class AgentResponse:
    """Response from the agent loop."""

    content: str
    messages: List[AgentMessage]
    tool_calls_made: int
    iterations: int
    stopped_reason: str  # "complete", "max_iterations", "error"
    error: Optional[str] = None
    # Populated by headless --output-schema runs: the extracted JSON payload
    # and any schema-validation errors (empty list means valid).
    structured_output: Optional[Any] = None
    schema_errors: Optional[List[str]] = None
    rubric_result: Optional[Dict[str, Any]] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    total_tokens: Optional[int] = None
    cached_tokens: Optional[int] = None
    cost_usd: Optional[float] = None
    cost_currency: Optional[str] = None


def _empty_response_notice(provider: str, model: str) -> str:
    return (
        f"⚠️ The model '{provider}/{model}' returned an empty response. This could mean:\n\n"
        "• The model is not responding properly\n"
        "• The model may be overloaded or unavailable\n"
        "• The model format may not be compatible\n\n"
        "Try a different model or check your provider configuration."
    )


class ToolApprovalRequired(RuntimeError):
    """Raised internally when a tool call must pause for HITL approval."""

    def __init__(self, tool_name: str, arguments: Dict[str, Any], tool_call_id: str | None):
        super().__init__(f"Approval required for tool: {tool_name}")
        self.tool_name = tool_name
        self.arguments = dict(arguments)
        self.tool_call_id = tool_call_id
        # Filled by the batch executor: results of calls in the same turn that
        # already ran (by position) and the position of the paused call.
        self.completed: Dict[int, Tuple[str, str, Dict[str, Any], Any]] = {}
        self.call_index: int = -1


class AgentLoop:
    """Minimal agent loop for fair model testing.

    Usage:
        gateway = LiteLLMGateway()
        tools = ToolRegistry.default()
        config = AgentConfig(provider="anthropic", model="claude-sonnet-4-20250514")

        agent = AgentLoop(gateway, tools, config)
        response = await agent.run("Fix the bug in main.py")

    Performance features:
        - Tool definitions cached at initialization
        - Message conversion cached with hash lookup
        - Parallel tool execution via asyncio.gather
    """

    def __init__(
        self,
        gateway: GatewayInterface,
        tools: ToolRegistry,
        config: AgentConfig,
        on_tool_call: Optional[Callable[[str, Dict], None]] = None,
        on_tool_result: Optional[Callable[[str, ToolResult], None]] = None,
        on_thinking: Optional[Callable[[str], Awaitable[None]]] = None,
        parallel_tools: bool = True,  # Enable parallel tool execution
        mcp_executor: Optional[
            Callable[[str, str, Dict], Awaitable[ToolResult]]
        ] = None,  # (server_id, tool_name, args) -> ToolResult
        mcp_tools: Optional[List[ToolDefinition]] = None,  # MCP tool definitions to include
        include_mcp: bool = False,  # Automatically inject MCP search/execute tools
        permission_manager: Optional[PermissionManager] = None,
        hooks: Optional["HookRegistry"] = None,  # Lifecycle hooks (before/after llm/tool/turn)
        allow_peer_agents: bool = True,  # False inside sub/peer agents (no nesting)
        systemone_client: Optional[Any] = None,
        on_systemone: Optional[Callable[[Dict[str, Any]], None]] = None,
        tool_router: Optional[Any] = None,
        suppress_raw_mcp_tools: bool = False,
        extra_system_instructions: str = "",
        mcp_targets: Optional[Dict[str, Tuple[str, str]]] = None,
    ):
        self.gateway = gateway
        self.tools = tools
        self.config = config
        self.on_tool_call = on_tool_call
        self.on_tool_result = on_tool_result
        self.on_thinking = on_thinking
        self.parallel_tools = parallel_tools
        self.mcp_executor = mcp_executor
        self._mcp_tools = mcp_tools or []
        self._suppress_raw_mcp_tools = bool(suppress_raw_mcp_tools)
        self._extra_system_instructions = str(extra_system_instructions or "").strip()
        self._mcp_targets: Dict[str, Tuple[str, str]] = dict(mcp_targets or {})
        for td in self._mcp_tools:
            if td.name not in self._mcp_targets and td.name.startswith("mcp_"):
                match = re.match(r"^\[MCP:([^\]]+)\]", str(td.description or "").strip())
                if match:
                    srv = match.group(1).strip()
                    prefix = f"mcp_{srv}_"
                    if td.name.startswith(prefix) and len(td.name) > len(prefix):
                        self._mcp_targets[td.name] = (srv, td.name[len(prefix) :])
        self.include_mcp = include_mcp and config.loop_policy.mcp
        if self.include_mcp:
            try:
                from ..tools.mcp_tools import get_mcp_tools

                for tool in get_mcp_tools():
                    if self.tools.get(tool.name) is None:
                        self.tools.register(tool)
            except ImportError:
                pass
        if permission_manager:
            self.permission_manager = permission_manager
        elif config.require_confirmation:
            self.permission_manager = PermissionManager()
        else:
            # Still run dangerous-command checks, but allow normal tools by default.
            self.permission_manager = PermissionManager(PermissionConfig(default=Permission.ALLOW))

        # Initialize Context Manager
        from .context_manager import ContextManager

        self.context_manager = ContextManager(
            max_tokens=config.max_context_tokens,
            model_name=config.model,
        )

        # Build system prompt (cached via module-level function)
        self.system_prompt = self._build_system_prompt()

        # Session ID for tool context
        self.session_id = config.session_id or str(uuid.uuid4())

        # Session storage (JSONL) if enabled
        self._session_manager: Optional[SessionManager] = None
        if config.enable_session_storage:
            self._session_manager = SessionManager(storage_dir=config.session_storage_dir)
            self._session_manager.start_session(
                session_id=self.session_id,
                provider=config.provider,
                model=config.model,
                harness_id=config.harness_id,
                harness_source=config.harness_source,
                harness_digest=config.harness_digest,
                tool_contract_version=config.tool_contract_version,
            )

        # Apply the deferred-tool policy (env-gated) before the first compute
        # so heavy schemas stay out of the prompt until tool_search loads them.
        try:
            from ..tools.tool_search import apply_deferred_tool_policy
            from ..tools.discovery import resolve_discovery_settings

            self._discovery_settings = resolve_discovery_settings(config.harness_spec)
            apply_deferred_tool_policy(
                self.tools,
                provider=config.provider,
                model=config.model,
                policy=getattr(
                    getattr(config.harness_spec, "model_policy", None), "config", {}
                ).get("deferred_tools", ""),
            )
            if self._discovery_settings.enabled and self._discovery_settings.mode == "unified":
                apply_deferred_tool_policy(
                    self.tools,
                    provider=config.provider,
                    model=config.model,
                    policy="all",
                )
                from ..tools.tool_search import ToolSearchTool

                if self.tools.get("tool_search") is None:
                    self.tools.register(ToolSearchTool())
                if self._discovery_settings.mcp_mode == "deferred_tools":
                    self.tools.defer("mcp_search", "mcp_execute")
                elif self._discovery_settings.mcp_mode == "disabled":
                    self.tools.defer(
                        "mcp_search",
                        "mcp_execute",
                        "mcp_list_resources",
                        "mcp_read_resource",
                        "mcp_list_prompts",
                        "mcp_get_prompt",
                    )
        except ImportError:
            self._discovery_settings = None

        # Offline DeepSWE must not leave web tools deferred: tool_search would
        # activate them, and the container has no network.
        try:
            from ..tools.tool_search import drop_offline_tools

            drop_offline_tools(self.tools)
        except ImportError:
            pass

        # PERFORMANCE: Cache tool definitions, recomputed when the registry
        # version changes (deferred-tool activation).
        self._cached_tool_defs: List[ToolDefinition] = self._compute_tool_definitions()
        self._cached_tool_defs_version: int = getattr(self.tools, "version", 0)

        # PERFORMANCE: Cache for converted messages (avoid repeated conversions)
        self._message_cache: Dict[Tuple, Message] = {}

        # Cancellation support
        self._cancelled = False
        self.pause_on_approval = False
        self._pending_approval: Optional[Dict[str, Any]] = None
        # Paused turn state kept so an approved tool call resumes the model
        # turn instead of ending it with the raw tool output.
        self._approval_continuation: Optional[Dict[str, Any]] = None
        self._approved_tool_call_ids: set[str] = set()
        self._approval_receipts: dict = {}

        # Per-model byte cap for tool output (computed once - same provider/model
        # for the lifetime of the loop). Passed into ToolContext so individual
        # tools (BashTool, web fetchers, ...) can size their truncation budget.
        from .terminal_output_limits import calculate_terminal_output_limit_for_model

        self._tool_output_byte_cap = calculate_terminal_output_limit_for_model(
            config.provider, config.model
        )

        # Lifecycle hook registry. Empty by default; plugins or test fixtures
        # register against it. See agent/hooks.py for the hook points.
        from .hooks import HookRegistry

        self.hooks: HookRegistry = hooks if hooks is not None else HookRegistry()
        self._systemone_client = systemone_client
        self.on_systemone = on_systemone
        if tool_router is None:
            try:
                from ..systemone.tool_router import build_tool_router
                from ..systemone.config import resolve_systemone

                decision_settings = resolve_systemone(
                    spec=config.harness_spec, explicit=config.systemone
                )
                tool_router = build_tool_router(
                    decision_settings=decision_settings if decision_settings.enabled else None
                )
            except (ImportError, ValueError):
                tool_router = None
        self.tool_router = tool_router
        self.last_tool_routing_plan = None
        self._current_iteration: int = 0
        # session_start fires once per AgentLoop instance, on the first run().
        self._session_started: bool = False

        # Doom-loop guard; re-armed at the start of each run.
        from .loop_guard import DoomLoopDetector

        self._doom_guard: Optional[DoomLoopDetector] = None

        # In-run steering: user messages queued while the agent works are
        # injected at the next iteration boundary instead of waiting for the
        # whole run to finish. Thread-safe - the TUI enqueues from its own
        # thread.
        import collections
        import threading

        self._steering_queue: "collections.deque[str]" = collections.deque()
        self._steering_lock = threading.Lock()
        self.run_active: bool = False

        # Per-call system reminders (changed files, stale todos).
        self._reminder_state: Dict[str, Any] = {}

        # Aggregate diff of the most recent turn's file changes.
        self.last_turn_diff: str = ""
        # Latest sanitized progressive-discovery event for the TUI. This is
        # intentionally in-memory and never contains tool arguments or output.
        self.last_discovery_event: Dict[str, Any] = {}

        # Peer agents (spawn_agent/...). Lazily created; None inside
        # sub/peer agents so the hierarchy stays one level deep.
        self._allow_peer_agents = allow_peer_agents and config.loop_policy.peer_agents
        self._peer_manager: Optional[Any] = None

    def _exec_policy(self):
        """User exec-policy rules, loaded once per loop instance."""
        if not hasattr(self, "_exec_policy_cache"):
            from .exec_policy import ExecPolicy

            self._exec_policy_cache = ExecPolicy.load(self.config.working_directory)
        return self._exec_policy_cache

    def _prompt_tool_mode(self) -> bool:
        """True when tools go through the prompt instead of the native channel."""
        from .text_tool_calls import is_prompt_format

        return self.config.tools_enabled and is_prompt_format(self.config.tool_call_format)

    def _local_lean_profile(self) -> bool:
        from .local_reliability import lean_profile

        if not self._is_local_reliability():
            return False
        return lean_profile(
            self.config.provider, self.config.model, self._effective_context_window()
        )

    def _is_local_reliability(self) -> bool:
        from .local_reliability import LOCAL_PROVIDERS

        return (self.config.provider or "").lower() in LOCAL_PROVIDERS

    def _system_prompt_for_run(self) -> str:
        """Keep project/custom instructions; use a lean base on small local models."""
        prompt = self.system_prompt
        if self._local_lean_profile():
            from .local_reliability import LEAN_INSTRUCTIONS

            prompt = (
                _cached_system_prompt(
                    level=SystemPromptLevel.MINIMAL,
                    working_directory=str(self.config.working_directory),
                    custom_prompt=self.config.custom_system_prompt,
                    job_description=self.config.job_description,
                    provider=self.config.provider,
                    model=self.config.model,
                )
                + "\n"
                + LEAN_INSTRUCTIONS
            )
        if not self._prompt_tool_mode():
            return prompt
        from .text_tool_calls import render_tool_catalog

        catalog = render_tool_catalog(self._get_tool_definitions())
        return f"{prompt}\n{catalog}" if catalog else prompt

    def _extract_prompt_tool_calls(
        self, content: str, native_tool_calls: Optional[List[Dict]]
    ) -> Tuple[str, Optional[List[Dict]]]:
        """Lift explicit local text calls only when tools are enabled for this run."""
        if not self.config.tools_enabled:
            return content, None
        if self.config.plan_mode:
            return content, native_tool_calls
        if native_tool_calls:
            return content, native_tool_calls
        if self._is_local_reliability():
            from .local_reliability import extract_local_calls
            from superqode.local.diagnostics import counters

            cleaned, extracted = extract_local_calls(content)
            if extracted:
                counters("text_calls", len(extracted))
                return cleaned, extracted
        if self._prompt_tool_mode():
            from .text_tool_calls import extract_text_tool_calls

            cleaned, extracted = extract_text_tool_calls(content or "")
            if extracted:
                return cleaned, extracted
        return content, native_tool_calls

    def _get_peer_manager(self):
        if not self._allow_peer_agents:
            return None
        if self._peer_manager is None:
            from .peer_agents import PeerAgentManager

            self._peer_manager = PeerAgentManager(
                self._create_peer_loop,
                parent_session_id=self.session_id,
                storage_dir=self.config.session_storage_dir,
            )
        return self._peer_manager

    def _create_peer_loop(
        self,
        task_name: str,
        session_id: str | None = None,
    ) -> "AgentLoop":
        """Build an isolated loop for one peer agent (no nesting, no storage)."""
        agent_spec = self._peer_agent_spec(task_name)
        peer_config = replace(
            self.config,
            session_id=session_id or f"{self.session_id}:peer:{task_name}",
            enable_session_storage=True,
            model=getattr(agent_spec, "model", None) or self.config.model,
            custom_system_prompt=getattr(agent_spec, "system_prompt", None)
            or self.config.custom_system_prompt,
            job_description=getattr(agent_spec, "role", None) or self.config.job_description,
            max_iterations=getattr(agent_spec, "max_iterations", None)
            or self.config.max_iterations,
        )
        peer_tools = self.tools
        if agent_spec is not None and getattr(agent_spec, "tools", ()):
            peer_tools = self.tools.filtered([str(tool) for tool in agent_spec.tools])
        peer_loop = AgentLoop(
            gateway=self.gateway,
            tools=peer_tools,
            config=peer_config,
            on_tool_call=self.on_tool_call,
            on_tool_result=self.on_tool_result,
            on_thinking=self.on_thinking,
            on_systemone=getattr(self, "on_systemone", None),
            parallel_tools=self.parallel_tools,
            mcp_executor=self.mcp_executor,
            mcp_tools=self._mcp_tools,
            include_mcp=self.include_mcp,
            permission_manager=self.permission_manager,
            allow_peer_agents=False,
        )
        if agent_spec is not None:
            peer_loop.pause_on_approval = True
        return peer_loop

    def _peer_agent_spec(self, task_name: str):
        spec = self.config.harness_spec
        agents = getattr(spec, "agents", ()) if spec is not None else ()
        if not agents:
            return None
        primary = agents[0]
        delegated = set(getattr(primary, "delegates_to", ()) or ())
        normalized_task = _normalize_peer_agent_name(task_name)
        for agent in agents:
            if agent.id not in delegated:
                continue
            if _normalize_peer_agent_name(str(agent.id)) == normalized_task:
                return agent
        return None

    def _doom_threshold(self) -> int:
        """Doom-loop threshold; SUPERQODE_DOOM_LOOP_THRESHOLD overrides config."""
        raw = os.environ.get("SUPERQODE_DOOM_LOOP_THRESHOLD", "").strip()
        if raw:
            try:
                return max(0, int(raw))
            except ValueError:
                pass
        return self.config.doom_loop_threshold

    def _arm_doom_guard(self) -> None:
        from .loop_guard import DoomLoopDetector

        self._doom_guard = DoomLoopDetector(self._doom_threshold())
        from .local_reliability import ToolRetryBudget

        self._local_tool_retry_budget = ToolRetryBudget()

    # ------------------------------------------------------------------
    # In-run steering: messages typed while the agent works
    # are injected between iterations, not after the run.
    # ------------------------------------------------------------------

    def steer(self, message: str) -> bool:
        """Queue a user message for injection at the next iteration boundary.

        Safe to call from any thread. Returns True when a run is active (the
        message will be picked up mid-run); False when idle (the caller
        should submit it as a normal prompt instead).
        """
        text = (message or "").strip()
        if not text:
            return self.run_active
        with self._steering_lock:
            self._steering_queue.append(text)
        return self.run_active

    def steering_pending(self) -> bool:
        with self._steering_lock:
            return bool(self._steering_queue)

    def _drain_steering(self, messages: List["AgentMessage"]) -> List[str]:
        """Move queued steering messages into the conversation. Returns them."""
        with self._steering_lock:
            drained = list(self._steering_queue)
            self._steering_queue.clear()
        for text in drained:
            messages.append(AgentMessage(role="user", content=text))
            if self._session_manager:
                self._session_manager.add_user_message(text)
        return drained

    def _collect_reminder_messages(
        self, iteration: int, user_message: str = ""
    ) -> List["AgentMessage"]:
        """Per-call synthetic reminders; attached to the request, never to history."""
        if not self.config.loop_policy.reminders:
            return []
        try:
            from .reminders import collect_reminders, format_reminder_message

            texts = collect_reminders(
                session_id=self.session_id,
                working_directory=self.config.working_directory,
                iteration=iteration,
                state=self._reminder_state,
                user_message=user_message,
            )
        except Exception:
            return []
        if not texts:
            return []
        return [AgentMessage(role="user", content=format_reminder_message(texts))]

    def _build_system_prompt(self) -> str:
        """Build the system prompt based on config (uses cached function)."""
        base = _cached_system_prompt(
            level=self.config.system_prompt_level,
            working_directory=str(self.config.working_directory),
            custom_prompt=self.config.custom_system_prompt,
            job_description=self.config.job_description,
            provider=self.config.provider,
            model=self.config.model,
        )
        extra = getattr(self, "_extra_system_instructions", "")
        if extra:
            return f"{base}\n\n{extra}" if base else extra
        return base

    def _profile_kwargs(self) -> Dict[str, Any]:
        """Resolve the active model profile's request kwargs.

        Runs ``pre_init`` once per spec, then returns the profile's
        ``init_kwargs`` merged with ``init_kwargs_factory()`` output.
        Caller-supplied kwargs at the gateway call site still override
        these  -  caller wins by passing them as explicit arguments.
        """
        run_pre_init_once(self.config.provider, self.config.model)
        profile = resolve_model_profile(self.config.provider, self.config.model)
        kwargs = profile.resolve_kwargs()
        if self.config.provider == "apple-foundation" and self.config.context_window > 0:
            kwargs["apple_context_limit"] = self.config.context_window
        if self.config.provider == "swift-mlx" and self.config.context_window > 0:
            kwargs["swift_mlx_context_limit"] = self.config.context_window
        return kwargs

    def _compute_tool_definitions(self) -> List[ToolDefinition]:
        """Compute tool definitions for the current registry state.

        Definitions are sorted by name so that the rendered request prefix is
        byte-stable across processes. This matters for providers that key a
        cached KV checkpoint on the rendered prefix (DS4, Anthropic prompt
        caching, OpenAI prompt caching); even a reordering of tool schemas
        forces a cold prefill.

        Deferred tools (see ``ToolRegistry.defer`` / the tool_search tool) are
        excluded until activated; recomputation happens whenever the registry
        version changes.
        """
        if not self.config.tools_enabled:
            return []

        definitions = []
        active = (
            self.tools.active_tools() if hasattr(self.tools, "active_tools") else self.tools.list()
        )
        for tool in active:
            definitions.append(
                ToolDefinition(
                    name=tool.name,
                    description=tool.description,
                    parameters=tool.parameters,
                )
            )

        # Inject MCP search/execute tools if requested
        discovery_owns_mcp = bool(
            getattr(self, "_discovery_settings", None)
            and self._discovery_settings.enabled
            and self._discovery_settings.mode == "unified"
            and self._discovery_settings.mcp_mode in {"deferred_tools", "disabled"}
        )
        if self.include_mcp and not discovery_owns_mcp:
            try:
                from ..tools.mcp_tools import get_mcp_tools

                mcp_tools = get_mcp_tools()
                for t in mcp_tools:
                    # Avoid duplicates
                    if not any(d.name == t.name for d in definitions):
                        definitions.append(
                            ToolDefinition(
                                name=t.name,
                                description=t.description,
                                parameters=t.parameters,
                            )
                        )
            except ImportError:
                pass

        # Add explicitly passed MCP tools if available, allowed by loop policy,
        # and not superseded by Workbench Code Mode's typed `mcp.*` namespace.
        if (
            not discovery_owns_mcp
            and self.config.loop_policy.mcp
            and not getattr(self, "_suppress_raw_mcp_tools", False)
        ):
            definitions.extend(self._mcp_tools)

        # Hide tools the resolved model profile excludes.
        profile = resolve_model_profile(self.config.provider, self.config.model)
        if profile.excluded_tools:
            definitions = [d for d in definitions if d.name not in profile.excluded_tools]

        # Keep the initial prefix deterministic, then append newly activated
        # schemas so progressive discovery preserves provider cache prefixes.
        previous_names = [definition.name for definition in getattr(self, "_cached_tool_defs", ())]
        by_name = {definition.name: definition for definition in definitions}
        ordered_names = [name for name in previous_names if name in by_name]
        ordered_names.extend(sorted(name for name in by_name if name not in ordered_names))
        return [by_name[name] for name in ordered_names]

    def _get_tool_definitions(self) -> List[ToolDefinition]:
        """Get tool definitions, recomputing when the registry changed.

        The cache is keyed by the registry version so activating a deferred
        tool (tool_search) is visible on the very next model call, while the
        common case stays a single attribute read.
        """
        version = getattr(self.tools, "version", 0)
        if version != self._cached_tool_defs_version:
            self._cached_tool_defs = self._compute_tool_definitions()
            self._cached_tool_defs_version = version
        from superqode.project_commands import command_tool_allowed

        definitions = [
            definition
            for definition in self._cached_tool_defs
            if command_tool_allowed(definition.name)
        ]
        if self._local_lean_profile():
            from .local_reliability import LEAN_TOOLS, compact_schema

            # Deferral is a schema-budget policy, not a permission boundary.
            # Keep the few permitted helpers usable without broad discovery.
            by_name = {d.name: d for d in definitions}
            excluded = resolve_model_profile(self.config.provider, self.config.model).excluded_tools
            for name in sorted(LEAN_TOOLS):
                tool = self.tools.get(name)
                if (
                    name not in by_name
                    and name not in excluded
                    and tool is not None
                    and command_tool_allowed(name)
                ):
                    by_name[name] = ToolDefinition(name, tool.description, tool.parameters)
            definitions = [
                ToolDefinition(
                    name=d.name,
                    description=d.description.split("\n")[0][:120],
                    parameters=compact_schema(d.parameters),
                )
                for d in (by_name[name] for name in sorted(by_name))
                if d.name in LEAN_TOOLS
            ]
        return definitions

    def _convert_message(self, m: AgentMessage) -> Message:
        """Convert a single message with caching."""
        key = _message_to_tuple(m)
        if key not in self._message_cache:
            self._message_cache[key] = Message(
                role=m.role,
                content=m.content,
                tool_calls=m.tool_calls,
                tool_call_id=m.tool_call_id,
                name=m.name,
                reasoning_content=m.reasoning_content,
            )
        return self._message_cache[key]

    def _convert_messages(self, messages: List[AgentMessage]) -> List[Message]:
        """Convert messages to gateway format, repairing any dangling tool calls.

        Every model send goes through here, so this is where we guarantee the
        history is valid (each assistant tool_call has a tool result).
        """
        return [self._convert_message(m) for m in repair_dangling_tool_calls(messages)]

    def _load_stored_messages(self) -> List[AgentMessage]:
        """Load stored conversation messages for resumed sessions."""
        if not self._session_manager:
            return []

        restored: List[AgentMessage] = []
        for message in self._session_manager.context_messages(
            limit=self.config.session_history_limit
        ):
            restored.append(
                AgentMessage(
                    role=message.role,
                    content=message.content,
                    tool_calls=message.tool_calls,
                    tool_call_id=message.tool_call_id,
                    name=message.tool_name,
                )
            )
        # A session may have been saved mid-tool-call; repair so the resumed
        # history is valid before the first model send.
        return repair_dangling_tool_calls(restored)

    def _refresh_opt_in_instructions(self, messages: List["AgentMessage"]) -> List["AgentMessage"]:
        """Pin matching AGENTS.md sections before a model call.

        Unset ``SUPERQODE_CONDITIONAL_INSTRUCTIONS`` returns the same list.
        """
        try:
            from .instructions import conditional_instructions_enabled, refresh_pinned_instructions

            if not conditional_instructions_enabled():
                return messages
            return refresh_pinned_instructions(messages, self.config.working_directory)
        except Exception:
            return messages

    def _ensure_context_chunk_tool(self) -> None:
        """Expose read_context_chunk only after an enforce stub stored an original."""
        tools = getattr(self, "tools", None)
        if tools is None or not hasattr(tools, "get") or not hasattr(tools, "register"):
            return
        if tools.get("read_context_chunk") is not None:
            return
        from ..tools.context_tools import ReadContextChunkTool

        tools.register(ReadContextChunkTool())

    def _include_context_chunk_tool(self, tool_defs: List[ToolDefinition]) -> List[ToolDefinition]:
        """Keep the chunk reader visible after a router has frozen the catalogue."""
        if any(item.name == "read_context_chunk" for item in tool_defs):
            return tool_defs
        tools = getattr(self, "tools", None)
        tool = (
            tools.get("read_context_chunk") if tools is not None and hasattr(tools, "get") else None
        )
        if tool is None:
            return tool_defs
        return [
            *tool_defs,
            ToolDefinition(
                name=tool.name,
                description=tool.description,
                parameters=tool.parameters,
            ),
        ]

    def _context_chunk(self, chunk_id: str) -> Optional[str]:
        from ..systemone.context_prune import context_original

        return context_original(self, chunk_id)

    def _context_page(self, chunk_id: str, *, offset: int = 0, limit: int = 4000):
        from ..harness.context_artifacts import ContextArtifactStore, originating_tool

        store = getattr(self, "_context_artifact_store", None)
        if store is None:
            spec = getattr(self.config, "harness_spec", None)
            settings = (getattr(getattr(spec, "runtime", None), "config", None) or {}).get(
                "context", {}
            )
            store = ContextArtifactStore(settings.get("store_path"))
        if not chunk_id.startswith("ctx_"):
            chunk_id = store.resolve_alias(self.session_id, chunk_id)
        try:
            record = store.describe(self.session_id, chunk_id)
            manager = getattr(self, "permission_manager", None)
            if manager is not None:
                from ..tools.permissions import Permission

                if (
                    manager.check_permission(
                        originating_tool(record.metadata), record.metadata.get("arguments", {})
                    )
                    == Permission.DENY
                ):
                    raise PermissionError("Originating resource permission revoked")
            return store.read_page(self.session_id, chunk_id, offset=offset, limit=limit)
        except LookupError:
            from superqode.execution_recovery import active_recovery
            from ..workorders.evidence import read_workorder_evidence

            return read_workorder_evidence(
                active_recovery(),
                chunk_id,
                self.config.working_directory,
                offset=offset,
                limit=limit,
                permission_manager=getattr(self, "permission_manager", None),
            )

    async def _prepare_host_context(self, messages):
        if self.config.tool_contract_version == "silicon-v1":
            from ..harness.silicon import project_context

            return project_context(
                messages, self._get_tool_definitions(), self._effective_context_window()
            )
        from ..harness.core_context import prepare_core_context

        return await prepare_core_context(self, messages)

    def _create_tool_context(self) -> ToolContext:
        """Create context for tool execution."""
        return ToolContext(
            session_id=self.session_id,
            working_directory=self.config.working_directory,
            require_confirmation=self.config.require_confirmation,
            tool_registry=self.tools,
            sub_agent_runner=self._run_sub_agent,
            max_output_bytes=self._tool_output_byte_cap,
            peer_manager=self._get_peer_manager(),
            permission_manager=self.permission_manager,
            context_status=self._context_status,
            context_chunk=self._context_chunk,
            context_page=self._context_page,
            systemone=self.config.systemone,
            systemone_client=self._systemone_client,
            harness_store=self.config.harness_store,
            harness_spec=self.config.harness_spec,
            harness_run_id=self.config.harness_run_id,
            harness_root_run_id=self.config.harness_root_run_id,
            harness_runtime=self.config.harness_runtime,
            harness_provider=self.config.provider,
            harness_model=self.config.model,
            harness_sandbox_backend=self.config.harness_sandbox_backend,
            delegation_depth=self.config.harness_delegation_depth,
            mcp_allowed=self.config.loop_policy.mcp,
            on_discovery=self._record_discovery_event,
            execute_tool=self._execute_tool,
            execute_nested_tool=self._execute_nested_tool,
            execute_mcp_tool=self._execute_mcp_tool,
        )

    async def _execute_nested_tool(
        self,
        name: str,
        arguments: Dict[str, Any],
        tool_call_id: Optional[str] = None,
    ) -> ToolResult:
        """Governed call from inside a sandbox; ASK is refused instead of pausing."""
        return await self._observed_nested(name, arguments, tool_call_id)

    async def _observed_nested(self, name, arguments, identity, target=None):
        from ..runtime.tool_events import invocation

        identity = identity or uuid.uuid4().hex
        self._observe_execution(
            "nested_call",
            tool_name=name,
            tool_call_id=identity,
            parent_tool_call_id=invocation.get(),
            mcp_target=target,
        )
        try:
            result = await self._execute_tool(
                name, arguments, tool_call_id=identity, _mcp_target=target, _nested=True
            )
        except BaseException:
            self._observe_execution("nested_result", tool_call_id=identity, success=False)
            raise
        self._observe_execution("nested_result", tool_call_id=identity, success=result.success)
        return result

    async def _execute_mcp_tool(
        self,
        server_id: str,
        tool_name: str,
        arguments: Dict[str, Any],
        tool_call_id: Optional[str] = None,
    ) -> ToolResult:
        full_name = f"mcp_{server_id}_{tool_name}"
        self._mcp_targets[full_name] = (server_id, tool_name)
        return await self._observed_nested(
            full_name, arguments, tool_call_id, (server_id, tool_name)
        )

    def _record_discovery_event(self, event: Dict[str, Any]) -> None:
        """Expose the latest sanitized discovery lifecycle to local UX."""
        self.last_discovery_event = dict(event)

    def _record_request_payload(self, messages, tools) -> None:
        from ..providers.request_metrics import measure_request_payload

        if self._is_local_reliability():
            from superqode.local.diagnostics import counters

            counters("request_attempts")
            if self._local_lean_profile():
                counters("lean_requests")
        metrics = measure_request_payload(messages, tools)
        self.last_request_payload = metrics
        if self.config.harness_store is not None and self.config.harness_run_id:
            from ..harness.events import HarnessEvent

            self.config.harness_store.append_event(
                self.config.harness_run_id,
                HarnessEvent(
                    type="model.payload",
                    data={
                        **metrics,
                        "provider": self.config.provider,
                        "model": self.config.model,
                        "catalog_version": self.tools.version,
                    },
                ),
            )

    def _context_status(self) -> Dict[str, Any]:
        """Live context-budget snapshot for the get_context_remaining tool."""
        window = self._effective_context_window()
        threshold, _keep_recent, _window = self._compaction_budgets()
        messages = getattr(self, "_current_messages", None)
        used = None
        if messages:
            try:
                msg_dicts = [
                    {
                        "role": m.role,
                        "content": _content_for_counting(m.content),
                        "tool_calls": m.tool_calls,
                        "tool_call_id": m.tool_call_id,
                        "name": m.name,
                        "reasoning_content": m.reasoning_content,
                    }
                    for m in messages
                ]
                used = self.context_manager.count_tokens(msg_dicts)
            except Exception:
                used = None
        status = {"window": window, "used": used, "compaction_threshold": threshold}
        if self._is_local_reliability():
            from superqode.local.diagnostics import counters

            status["local_reliability"] = {
                "lean_mode": self._local_lean_profile(),
                "counters": counters(),
            }
        return status

    def _lifecycle_context(self) -> "LifecycleContext":
        """Build the lifecycle context passed to hooks."""
        from .hooks import LifecycleContext

        return LifecycleContext(
            session_id=self.session_id,
            provider=self.config.provider,
            model=self.config.model,
            working_directory=self.config.working_directory,
            iteration=self._current_iteration,
        )

    async def _run_sub_agent(self, task_description: str, metadata: Dict[str, Any]) -> str:
        """Run a delegated task in an isolated child AgentLoop."""
        child_depth = int(metadata.get("delegation_depth", 1))
        allowed_tools = metadata.get("allowed_tools")
        read_only = bool(metadata.get("read_only"))

        child_tools = self.tools
        if read_only:
            # Strictly read-only, non-network, non-recursive toolset for sandboxed fan-out.
            ro_names = [
                t.name
                for t in self.tools.list()
                if getattr(t, "read_only", False)
                and t.name not in {"run_code", "web_search", "web_fetch", "fetch", "download"}
            ]
            if allowed_tools is not None:
                allowed_set = set(allowed_tools)
                ro_names = [name for name in ro_names if name in allowed_set]
            child_tools = self.tools.filtered(ro_names)
        elif allowed_tools is not None:
            child_tools = self.tools.filtered(list(allowed_tools))

        child_loop_policy = self.config.loop_policy
        child_max_iterations = self.config.max_iterations
        if read_only:
            child_loop_policy = replace(self.config.loop_policy, mcp=False, peer_agents=False)
            requested_iter = metadata.get("max_iterations")
            child_max_iterations = int(requested_iter) if requested_iter else 8
            if child_max_iterations <= 0:
                child_max_iterations = 8
        elif metadata.get("max_iterations") is not None:
            child_max_iterations = int(metadata["max_iterations"])

        child_config = replace(
            self.config,
            session_id=f"{self.session_id}:sub:{uuid.uuid4().hex[:8]}",
            enable_session_storage=False,
            harness_delegation_depth=child_depth,
            loop_policy=child_loop_policy,
            max_iterations=child_max_iterations,
        )

        child_permission_manager = self.permission_manager
        if read_only:
            from ..tools.permissions import TOOL_GROUPS, ToolGroup

            parent_cfg = getattr(self.permission_manager, "config", None)
            blocked = (
                ToolGroup.WRITE,
                ToolGroup.SHELL,
                ToolGroup.NETWORK,
                ToolGroup.AGENT,
            )
            base_groups = dict(getattr(parent_cfg, "groups", {}) or {})
            for blocked_group in blocked:
                base_groups[blocked_group] = Permission.DENY
            base_groups[ToolGroup.READ] = Permission.ALLOW
            base_groups[ToolGroup.SEARCH] = Permission.ALLOW
            # A per-tool ASK overrides the group. The runner cannot resume a
            # paused child, so read/search stays ALLOW and everything else DENY.
            tools = dict(getattr(parent_cfg, "tools", {}) or {})
            for name in ro_names:
                tools[name] = Permission.ALLOW
            for name, group in TOOL_GROUPS.items():
                if group in blocked:
                    tools[name] = Permission.DENY
            clamped_cfg = PermissionConfig(
                default=Permission.DENY,
                groups=base_groups,
                tools=tools,
                allow_patterns=[],
                deny_patterns=list(getattr(parent_cfg, "deny_patterns", []) or []),
            )
            child_permission_manager = PermissionManager(clamped_cfg)

        # Sub-agent shares the parent's runtime. For Phase 1 the parent always
        # *is* an AgentLoop (builtin runtime), so direct instantiation is correct.
        # Phase 2 TODO: propagate the parent's runtime name when ADK / other
        # backends can host sub-agents, and construct via create_runtime().
        child_loop = AgentLoop(
            gateway=self.gateway,
            tools=child_tools,
            config=child_config,
            on_tool_call=self.on_tool_call,
            on_tool_result=self.on_tool_result,
            on_thinking=self.on_thinking,
            on_systemone=getattr(self, "on_systemone", None),
            parallel_tools=self.parallel_tools,
            mcp_executor=None if read_only else self.mcp_executor,
            mcp_tools=[] if read_only else self._mcp_tools,
            include_mcp=False if read_only else self.include_mcp,
            permission_manager=child_permission_manager,
            hooks=self.hooks if read_only else None,
            allow_peer_agents=False,
            suppress_raw_mcp_tools=True if read_only else False,
        )
        # _run_sub_agent cannot resume a child that stops for approval.
        child_loop.pause_on_approval = False
        child_loop.session_id = child_config.session_id or child_loop.session_id

        original_create_context = child_loop._create_tool_context

        def create_child_context() -> ToolContext:
            ctx = original_create_context()
            ctx.delegation_depth = child_depth
            return ctx

        child_loop._create_tool_context = create_child_context  # type: ignore[method-assign]
        from ..runtime.tool_events import child_scope, invocation

        child_loop.on_execution_event = getattr(self, "on_execution_event", None)
        child_id = uuid.uuid4().hex
        parent = invocation.get()
        self._observe_execution("subagent_start", agent_id=child_id, parent_tool_call_id=parent)
        token = child_scope.set(child_id)
        try:
            result = await child_loop.run(task_description)
        except BaseException:
            self._observe_execution("subagent_result", agent_id=child_id, success=False)
            raise
        finally:
            child_scope.reset(token)
        self._observe_execution(
            "subagent_result", agent_id=child_id, success=result.stopped_reason == "complete"
        )

        if result.stopped_reason == "complete":
            return result.content
        if result.error:
            raise RuntimeError(result.error)
        raise RuntimeError(f"Sub-agent stopped: {result.stopped_reason}")

    async def _check_tool_permission(
        self,
        name: str,
        arguments: Dict[str, Any],
        tool_call_id: Optional[str] = None,
        *,
        _nested: bool = False,
    ) -> Optional[ToolResult]:
        from ..systemone.audit import finish_trace

        self.last_systemone_decision = None
        try:
            result = await self._check_tool_permission_inner(
                name, arguments, tool_call_id, _nested=_nested
            )
        except ToolApprovalRequired:
            finish_trace(self, tool_call_id, "ask")
            raise
        finish_trace(self, tool_call_id, "allow" if result is None else "deny", result)
        return result

    async def _check_tool_permission_inner(
        self,
        name: str,
        arguments: Dict[str, Any],
        tool_call_id: Optional[str] = None,
        *,
        _nested: bool = False,
    ) -> Optional[ToolResult]:
        """Apply central permission checks before any local tool executes.

        Order of authority:

        1. ``permission_request`` hooks fire first and can **deny** any call -
           even one the manager would auto-allow - so a harness permission policy
           (or custom hook) can veto allowed tools. A hook **allow** pre-approves
           an otherwise-ASK call.
        2. User exec-policy rules (.superqode/execpolicy.yaml) apply to shell
           commands: ``deny`` blocks outright, ``ask`` forces the approval
           prompt even for auto-allowed commands, ``allow`` pre-approves an
           otherwise-ASK command.
        3. The manager's own **deny** (e.g. dangerous-command guards) still wins
           over a permissive hook or rule - hard safety rules are not overridable.
        4. Opt-in System One may **deny** an otherwise-allowed call, or
           **allow** an otherwise-ASK call. Model ASK requires approval.
           Unavailable evaluations visibly fall back to the existing policy.
           YAML and manager denials never call the client.
        5. Manager **allow** passes through; otherwise (ASK) we honour a hook,
           rule, or System One allow, or fall back to the pause/prompt flow.
        """
        from superqode.project_commands import command_tool_allowed

        if not command_tool_allowed(name):
            return ToolResult(
                success=False,
                output="",
                error="Tool is outside this project command's allowed_tools.",
            )
        from .hooks import PERMISSION_REQUEST

        verdict = await self.hooks.fire_decision(
            PERMISSION_REQUEST, self._lifecycle_context(), name, arguments
        )
        if verdict.denied:
            return ToolResult(
                success=False,
                output="",
                error=verdict.message or f"Permission denied for tool: {name}",
                metadata={
                    "permission": "hook_denied",
                    "tool": name,
                    **({"reason": verdict.reason} if verdict.reason else {}),
                },
            )

        # User exec-policy rules for shell commands.
        rule_allow = False
        rule_ask = False
        if name in ("bash", "shell_session"):
            command = str(arguments.get("command") or "")
            rule = self._exec_policy().evaluate(command) if command else None
            if rule is not None:
                if rule.action == "deny":
                    return ToolResult(
                        success=False,
                        output="",
                        error=(
                            "Command blocked by exec policy"
                            + (f": {rule.reason}" if rule.reason else f" (rule: {rule.pattern})")
                        ),
                        metadata={"permission": "exec_policy_deny", "tool": name},
                    )
                rule_allow = rule.action == "allow"
                rule_ask = rule.action == "ask"

        permission = self.permission_manager.check_permission(name, arguments)
        if permission == Permission.DENY:
            return ToolResult(
                success=False,
                output="",
                error=(
                    f"Permission policy blocked this {name} tool call. "
                    "This does not mean repository access is unavailable; try an allowed read tool or a simpler read-only command."
                ),
                metadata={"permission": "deny", "tool": name},
            )

        from ..systemone.runtime import apply_systemone_gate

        from ..tools.approval_receipts import ApprovalReceipt, policy_revision

        receipt = getattr(self, "_approval_receipts", {}).get(tool_call_id or "")
        invocation_approved = isinstance(receipt, ApprovalReceipt) and receipt.matches(
            tool_call_id or "", name, arguments
        )

        baseline_allowed = (
            (permission == Permission.ALLOW and not rule_ask)
            or invocation_approved
            or ((verdict.allowed or rule_allow) and not rule_ask)
        )
        baseline = "allow" if baseline_allowed else "ask"
        so_denied, so_allow, so_ask = await apply_systemone_gate(self, name, arguments)
        if self.last_systemone_decision is not None:
            self.last_systemone_decision["policyAction"] = baseline
        if so_denied is not None:
            return so_denied

        if permission == Permission.ALLOW and not rule_ask and not so_ask:
            return None
        if invocation_approved:
            return None
        if (verdict.allowed or rule_allow or so_allow) and not rule_ask and not so_ask:
            return None

        if _nested:
            # Calls made from inside run_code cannot pause: the sandboxed
            # snippet would never resume, and parallel siblings would race
            # for the single approval slot. Refuse and point at the direct path.
            return ToolResult(
                success=False,
                output="",
                error=(
                    f"Tool `{name}` requires approval and cannot run inside run_code. "
                    "Call it directly as a top-level tool so it can be approved."
                ),
                metadata={"permission": "ask_denied", "tool": name, "nested": True},
            )

        if self.pause_on_approval:
            import uuid
            from superqode.governance import active_governance, evaluate_active_policy
            from ..tools.permissions import TOOL_GROUPS

            group = TOOL_GROUPS.get(name)
            policy = evaluate_active_policy(
                "tool_call",
                tool=name,
                arguments=arguments,
                tool_group=group.value if group is not None else "",
                risk=self.permission_manager.get_risk_level(name, arguments),
            )
            self._pending_governance = active_governance()

            self._pending_approval = {
                "index": 0,
                "tool_name": name,
                "arguments": dict(arguments),
                "tool_call_id": tool_call_id or uuid.uuid4().hex,
                "approval_id": uuid.uuid4().hex,
                "policy_revision": policy_revision(),
                "reason": policy.reason
                if policy.enforced
                else "Human approval required by execution permissions",
                "risk": self.permission_manager.get_risk_level(name, arguments),
            }
            raise ToolApprovalRequired(name, arguments, tool_call_id)

        consent_revision = policy_revision()
        approved = await self.permission_manager.request_permission(
            name,
            arguments,
            description=f"Agent requested tool `{name}`",
        )
        if approved:
            from ..tools.approval_receipts import issue_receipt

            if tool_call_id:
                issue_receipt(
                    self,
                    {
                        "tool_name": name,
                        "arguments": arguments,
                        "tool_call_id": tool_call_id,
                        "policy_revision": consent_revision,
                    },
                )
            return None
        return ToolResult(
            success=False,
            output="",
            error=f"Permission required for tool: {name}",
            metadata={"permission": "ask_denied", "tool": name},
        )

    async def _execute_tool(
        self,
        name: str,
        arguments: Dict[str, Any],
        tool_call_id: Optional[str] = None,
        *,
        _mcp_target: Optional[Tuple[str, str]] = None,
        _nested: bool = False,
    ) -> ToolResult:
        """Execute a single tool call.

        ``tool_call_id`` is threaded through so any tool calls nested
        inside this one (e.g. tools invoked by a sub-agent spawned via
        SubAgentTool) inherit it as ``parentToolCallId`` in their ACP
        ``_meta`` payload. Optional for backwards compatibility  -  if a
        caller doesn't supply it, no parent linkage is recorded.

        Hook coverage: ``before_tool_call`` fires once before any work
        happens; ``after_tool_call`` fires once with the final ``ToolResult``,
        even for permission denials and unknown-tool errors, so audit/log
        hooks see every attempted call.
        """
        if self._local_lean_profile():
            from .local_reliability import LEAN_TOOLS

            if name not in LEAN_TOOLS:
                return ToolResult(
                    success=False, output="", error="Tool is unavailable in local lean mode."
                )
        from ..acp.tool_call_context import acp_tool_call_context
        from .hooks import AFTER_TOOL_CALL, BEFORE_TOOL_CALL, CONTEXT_RETRIEVAL

        from superqode.governance import active_governance, governance_scope, load_governance

        if active_governance() is None:
            with governance_scope(
                load_governance(
                    self.config.working_directory, harness_spec=self.config.harness_spec
                )
            ):
                return await self._execute_tool(
                    name, arguments, tool_call_id, _mcp_target=_mcp_target, _nested=_nested
                )

        import uuid

        tool_call_id = tool_call_id or uuid.uuid4().hex

        lifecycle_ctx = self._lifecycle_context()
        self._supervision_operation = name
        self._supervision_last_event = f"Tool requested: {name}"

        async def _finalize(result: ToolResult) -> ToolResult:
            import hashlib
            from ..systemone.state import redact_evidence

            self._supervision_operation = ""
            self._supervision_last_event = (
                f"Tool {'completed' if result.success else 'failed'}: {name}"
            )

            result.metadata = {
                **(result.metadata or {}),
                "invocation_id": tool_call_id,
                "source_arguments": redact_evidence(arguments),
                "effective_arguments_sha256": hashlib.sha256(
                    json.dumps(arguments, sort_keys=True, default=str).encode()
                ).hexdigest(),
            }
            origin = (
                self.tools.activation_origin(name)
                if hasattr(self.tools, "activation_origin")
                else {}
            )
            if origin:
                result.metadata = {
                    **(result.metadata or {}),
                    "activatedByDiscovery": origin,
                }
                current = self.last_discovery_event
                if current.get("discoveryId") == origin.get("discoveryId"):
                    executions = list(current.get("executions") or [])
                    executions.append(
                        {
                            "tool": name,
                            "status": "success" if result.success else "error",
                            "permission": str(
                                (result.metadata or {}).get("permission") or "allowed"
                            ),
                        }
                    )
                    self.last_discovery_event = {**current, "executions": executions[-10:]}
            result = self._bound_tool_result(name, result, arguments=arguments)
            if name == "read_context_chunk":
                await self.hooks.fire(
                    CONTEXT_RETRIEVAL,
                    lifecycle_ctx,
                    {
                        "kind": "context_retrieval",
                        "success": result.success,
                        "reference": str(arguments.get("chunk_id", ""))[:128],
                        "offset": (result.metadata or {}).get("offset"),
                        "next_offset": (result.metadata or {}).get("next_offset"),
                        "chars": len(result.output),
                    },
                )
            await self.hooks.fire(AFTER_TOOL_CALL, lifecycle_ctx, name, arguments, result)
            return result

        if self.config.plan_mode:
            return await _finalize(
                ToolResult(
                    success=False,
                    output="",
                    error=f"Plan mode blocked tool execution: {name}",
                    metadata={"permission": "plan_mode_denied", "tool": name},
                )
            )

        if name.startswith("mcp_") and not self.config.loop_policy.mcp:
            return await _finalize(
                ToolResult(
                    success=False,
                    output="",
                    error="This execution profile disables MCP tools",
                    metadata={"permission": "profile_denied", "tool": name},
                )
            )

        # Handler hooks can deny a tool call outright or rewrite its arguments
        # before execution. Deny short-circuits; modify swaps in new arguments
        # that the rest of this call (and the after-hook) see.
        gate = await self.hooks.fire_decision(BEFORE_TOOL_CALL, lifecycle_ctx, name, arguments)
        if gate.denied:
            denied = (
                gate.result
                if isinstance(gate.result, ToolResult)
                else ToolResult(
                    success=False,
                    output="",
                    error=gate.message or f"Tool call blocked by hook: {name}",
                    metadata={
                        "permission": "hook_denied",
                        "tool": name,
                        **({"reason": gate.reason} if gate.reason else {}),
                    },
                )
            )
            return await _finalize(denied)
        if gate.modified:
            arguments = gate.arguments

        tool = self.tools.get(name)

        if not tool:
            # Check if it's an MCP tool (format: mcp_serverid_toolname, or explicit _mcp_target
            # when server_id itself contains underscores).
            if self.mcp_executor and name.startswith("mcp_"):
                denied = await self._check_tool_permission(
                    name, arguments, tool_call_id, _nested=_nested
                )
                if denied:
                    return await _finalize(denied)
                resolved_target = _mcp_target or self._mcp_targets.get(name)
                if resolved_target is not None:
                    server_id, tool_name = resolved_target
                else:
                    parts = name.split(
                        "_", 2
                    )  # mcp_serverid_toolname -> ["mcp", serverid, toolname]
                    if len(parts) == 3:
                        server_id, tool_name = parts[1], parts[2]
                    else:
                        server_id, tool_name = "", ""
                if server_id and tool_name:
                    try:
                        from ..tools.governed import DynamicTool, execute_governed_tool

                        ctx = self._create_tool_context()
                        ctx.invocation_id = tool_call_id
                        ctx.approval_receipt = self._approval_receipts.pop(tool_call_id, None)
                        result = await execute_governed_tool(
                            DynamicTool(
                                name, lambda args: self.mcp_executor(server_id, tool_name, args)
                            ),
                            arguments,
                            ctx,
                        )
                        return await _finalize(result)
                    except Exception as e:
                        return await _finalize(
                            ToolResult(success=False, output="", error=f"MCP tool error: {str(e)}")
                        )
            return await _finalize(
                ToolResult(success=False, output="", error=f"Unknown tool: {name}")
            )

        try:
            import jsonschema

            jsonschema.validate(arguments, tool.parameters)
        except jsonschema.ValidationError as exc:
            return await _finalize(
                ToolResult(
                    success=False, output="", error=f"Invalid arguments for {name}: {exc.message}"
                )
            )

        denied = await self._check_tool_permission(name, arguments, tool_call_id, _nested=_nested)
        if denied:
            return await _finalize(denied)

        ctx = self._create_tool_context()
        ctx.invocation_id = tool_call_id or ""
        ctx.approval_receipt = self._approval_receipts.pop(tool_call_id, None)

        try:
            from ..tools.governed import execute_governed_tool

            # Set this call's id as the parent for anything it spawns.
            # ContextVar propagates through asyncio.create_task automatically,
            # so SubAgentTool's background _execute_subtask sees it too.
            with acp_tool_call_context(parent_tool_call_id=tool_call_id):
                result = await execute_governed_tool(tool, arguments, ctx)
            return await _finalize(result)
        except ToolApprovalRequired:
            raise
        except Exception as e:
            return await _finalize(
                ToolResult(success=False, output="", error=f"Tool execution error: {str(e)}")
            )

    def _compaction_active(self) -> bool:
        """Auto-compaction is on by default; SUPERQODE_AUTO_COMPACT=0 opts out.

        The legacy ``enable_summarization`` flag, if explicitly set, also turns it
        on, but it no longer needs to be set for compaction to run.
        """
        env = os.environ.get("SUPERQODE_AUTO_COMPACT", "").strip().lower()
        if env in ("0", "false", "no", "off"):
            return False
        if env in ("1", "true", "yes", "on"):
            return True
        return True

    # Provider names that denote a self-hosted local server. For these we never
    # trust the static model catalog's window (that's the model-card maximum,
    # not the loaded one) - we probe the live server instead.
    _LOCAL_PROVIDERS = frozenset(
        {
            "ollama",
            "local-openai",
            "apple-foundation",
            "lmstudio",
            "lm-studio",
            "lm_studio",
            "vllm",
            "sglang",
            "mlx",
            "tgi",
            "llamacpp",
            "llama.cpp",
            "ds4",
            "dwarfstar",
            "local",
            "openai_compatible",
        }
    )

    def _provider_is_local(self) -> bool:
        p = (self.config.provider or "").lower()
        return any(token in p for token in self._LOCAL_PROVIDERS)

    def _use_fast_chat_path(self, user_message: str) -> bool:
        """Skip coding-agent scaffolding for obvious chat prompts.

        Applies to **local and cloud** providers (including Grok subscription /
        ``grok-cli``). A bare "Hello" must not pay for tool schemas, the full
        explore-the-codebase system prompt, repo reminders, or context probing.
        DS4 is intentionally excluded because it relies on a stable rendered
        prefix for KV-cache reuse.
        """
        if _is_ds4_provider(self.config.provider):
            return False
        if self.config.plan_mode or self._prompt_tool_mode():
            return False
        return _is_simple_conversational_query(user_message)

    def _fast_chat_system_message(self) -> "AgentMessage":
        provider = self.config.provider or "unknown"
        model = self.config.model or "unknown"
        return AgentMessage(
            role="system",
            content=(
                "You are a concise chat assistant in SuperQode. "
                f"Active model: `{provider}/{model}`. "
                "Answer the user directly in a short friendly reply. "
                "Do not use tools, list directories, search the repo, or scan source code."
            ),
        )

    async def _ensure_context_window(self) -> int:
        """Resolve and cache the real context window once per session.

        For local providers this probes the live server for the *loaded* window
        (Ollama num_ctx, llama.cpp n_ctx, vLLM max_model_len, etc.). An explicit
        ``config.context_window`` may lower the local contract, not enlarge it. Safe + best-effort.
        """
        if getattr(self, "_cached_context_window", 0):
            return self._cached_context_window
        if (
            self.config.context_window
            and self.config.context_window > 0
            and not self._provider_is_local()
        ):
            self._cached_context_window = int(self.config.context_window)
            self._context_window_source = "configured"
            return self._cached_context_window
        if self._provider_is_local():
            try:
                from superqode.providers.local.context_probe import (
                    resolve_local_context_window,
                )

                probed = await resolve_local_context_window(self.config.provider, self.config.model)
                if probed:
                    window, endpoint = probed
                    from superqode.local.context_contract import effective_context

                    window = effective_context(self.config.provider, self.config.model, window)
                    if self.config.context_window and self.config.context_window > 0:
                        window = min(window, int(self.config.context_window))
                    self._cached_context_window = window
                    self._context_window_source = f"loaded ({endpoint})"
                    return window
            except Exception:
                pass
            # Unknown local window: stay conservative rather than risk overflow.
            from superqode.local.context_contract import requested_context

            self._cached_context_window = requested_context(self.config.provider, self.config.model)
            if self.config.context_window and self.config.context_window > 0:
                self._cached_context_window = min(
                    self._cached_context_window, int(self.config.context_window)
                )
            self._context_window_source = "local-contract"
            return self._cached_context_window
        # Cloud/BYOK: the static catalog window is reliable.
        self._cached_context_window = self._effective_context_window()
        self._context_window_source = "model-info"
        return self._cached_context_window

    def _effective_context_window(self) -> int:
        """Best-guess context window (sync). Prefers the cached/probed value."""
        cached = getattr(self, "_cached_context_window", 0)
        if cached:
            return cached
        # Local configuration may lower, but never enlarge, the contract.
        if self._provider_is_local():
            from superqode.local.context_contract import requested_context

            window = requested_context(self.config.provider, self.config.model)
            return (
                min(window, int(self.config.context_window))
                if self.config.context_window and self.config.context_window > 0
                else window
            )
        if self.config.context_window and self.config.context_window > 0:
            return int(self.config.context_window)
        try:
            from superqode.providers.models import get_model_info

            info = get_model_info(self.config.provider, self.config.model)
            if info and getattr(info, "context_window", 0):
                return int(info.context_window)
        except Exception:
            pass
        return max(self.config.max_context_tokens, 8192)

    #: Default ceiling on auto-compaction trigger so 1M-context models compact
    #: before quadratic turn-by-turn prompt costs explode. Override with
    #: ``SUPERQODE_COMPACT_AT_TOKENS`` (``0`` / ``full`` disables the ceiling).
    DEFAULT_MAX_COMPACTION_TOKENS = 200_000

    @classmethod
    def _compaction_ceiling(cls) -> Optional[int]:
        raw = os.environ.get("SUPERQODE_COMPACT_AT_TOKENS", "").strip().lower()
        if not raw:
            return cls.DEFAULT_MAX_COMPACTION_TOKENS
        if raw in {"0", "off", "none", "full", "unlimited"}:
            return None
        try:
            value = int(raw)
        except ValueError:
            return cls.DEFAULT_MAX_COMPACTION_TOKENS
        return max(1024, value) if value > 0 else None

    @staticmethod
    def _session_budget_exceeded(total_tokens: int, total_cost: float) -> Optional[str]:
        """Return a stop reason when an optional session token or USD cap is hit.

        Controlled by ``SUPERQODE_MAX_SESSION_TOKENS`` (int) and
        ``SUPERQODE_MAX_SESSION_COST_USD`` (float). Unset or ``<= 0`` disables.
        """
        raw_tokens = os.environ.get("SUPERQODE_MAX_SESSION_TOKENS", "").strip()
        if raw_tokens:
            try:
                token_cap = int(raw_tokens)
            except ValueError:
                token_cap = 0
            if token_cap > 0 and total_tokens >= token_cap:
                return (
                    f"Session token budget reached ({total_tokens:,} / {token_cap:,} tokens). "
                    "Raise or unset SUPERQODE_MAX_SESSION_TOKENS to continue."
                )
        raw_cost = os.environ.get("SUPERQODE_MAX_SESSION_COST_USD", "").strip()
        if raw_cost:
            try:
                cost_cap = float(raw_cost)
            except ValueError:
                cost_cap = 0.0
            if cost_cap > 0 and total_cost >= cost_cap:
                return (
                    f"Session spend budget reached (${total_cost:.4f} / ${cost_cap:.2f} USD). "
                    "Raise or unset SUPERQODE_MAX_SESSION_COST_USD to continue."
                )
        return None

    def _bounded_max_tokens(self, messages, tools) -> Optional[int]:
        """Reply limit for this call.

        An explicit ``context_window`` (Harbor env, run metadata, or the spec)
        clamps the limit under the window. An unknown window leaves the
        configured limit unchanged, including None.
        """
        requested = self.config.max_tokens
        window = int(self.config.context_window or 0)
        if self._provider_is_local():
            from superqode.local.context_contract import DEFAULT_LOCAL_OUTPUT_TOKENS

            if requested is None:
                requested = DEFAULT_LOCAL_OUTPUT_TOKENS
            window = self._effective_context_window()
        if window <= 0:
            return requested
        estimated = 0
        try:
            estimated = self.context_manager.count_tokens(messages, tools)
        except Exception:
            try:
                estimated = self.context_manager.count_tokens(messages, None)
            except Exception:
                estimated = 0
        from .reply_limit import clamp_max_output_tokens

        return clamp_max_output_tokens(
            requested,
            context_window=window,
            estimated_input_tokens=estimated,
        )

    def _compaction_budgets(self) -> tuple[int, int, int]:
        """Return (trigger_threshold, keep_recent_tokens, window) for this model.

        Threshold = min(window - reserve, ceiling). Keep-recent is a token
        budget so we keep *meaningful* recent context regardless of how many
        messages that is. Both auto-scale to the model's window. The reserve
        floor (1024) and 20% fraction protect small local windows, where the
        system prompt + tool schemas alone can eat a couple thousand tokens.
        """
        window = self._effective_context_window()
        reserve = self.config.compaction_reserve_tokens or max(1024, min(16384, int(window * 0.20)))
        keep_recent = self.config.keep_recent_tokens or max(1024, min(24576, int(window * 0.40)))
        # Never let the kept tail + reserve swallow the whole window.
        if keep_recent + reserve >= window:
            keep_recent = max(512, int(window * 0.5) - reserve)
        threshold = max(1024, window - reserve)
        ceiling = self._compaction_ceiling()
        if ceiling is not None and threshold > ceiling:
            threshold = ceiling
        return threshold, keep_recent, window

    def _token_budgeted_split(
        self, messages: List["AgentMessage"], msg_dicts: List[Dict], keep_recent: int
    ) -> int:
        """Index splitting head (to compact) from the recent tail (to keep).

        Walks backward from the newest message, accumulating token estimates
        until ``keep_recent`` is reached. Returns the head/tail boundary index.
        """
        accumulated = 0
        boundary = len(messages)
        for idx in range(len(messages) - 1, -1, -1):
            try:
                accumulated += self.context_manager.count_tokens([msg_dicts[idx]])
            except Exception:
                accumulated += max(1, len(_content_for_counting(messages[idx].content)) // 4)
            boundary = idx
            if accumulated >= keep_recent:
                break
        return boundary

    # Tool outputs smaller than this aren't worth stubbing.
    _PRUNE_MIN_CHARS = 240
    # Skip the prune pass entirely when it would save less than this.
    _PRUNE_MIN_TOTAL_SAVINGS = 2000

    def _prune_stale_tool_outputs(
        self, messages: List["AgentMessage"], msg_dicts: List[Dict], keep_recent: int
    ) -> Tuple[List["AgentMessage"], int]:
        """Replace old tool outputs with short stubs, keeping the recent tail.

        Walks backwards accumulating token estimates; once the accumulated
        total exceeds ``keep_recent``, older tool outputs become prunable
        (the protected window is a token budget, and a single huge stale
        output that crosses it is exactly what should go). The current turn's tool results - anything after the last
        assistant message - are always protected regardless of size, since
        the model is about to reason over them.

        Returns ``(new_messages, saved_chars)``; ``saved_chars`` is 0 when
        nothing was pruned (savings below the floor). Original message objects
        are never mutated - pruned entries are fresh copies - so persisted
        session history is unaffected.
        """
        last_assistant = max(
            (i for i, m in enumerate(messages) if m.role == "assistant"),
            default=len(messages),
        )
        replacements: List[Tuple[int, str]] = []
        saved = 0
        accumulated = 0
        for idx in range(len(messages) - 1, -1, -1):
            msg = messages[idx]
            try:
                accumulated += self.context_manager.count_tokens([msg_dicts[idx]])
            except Exception:
                accumulated += max(1, len(_content_for_counting(msg.content)) // 4)
            if accumulated <= keep_recent:
                continue  # inside the protected recent budget
            if idx >= last_assistant:
                continue  # current turn's results: always protected
            if msg.role == "user" and isinstance(msg.content, list):
                # Stale image attachment: the data URL dominates a local
                # model's window. Keep the textual note, drop the pixels.
                saved += 4000  # matches the flat per-image counting charge
                replacements.append(
                    (
                        idx,
                        "[Old image attachment removed to save context. Re-run view_image if needed.]",
                    )
                )
                continue
            if msg.role != "tool":
                continue
            content = msg.content or ""
            if len(content) <= self._PRUNE_MIN_CHARS:
                continue
            stub = (
                f"[Old output of '{msg.name or 'tool'}' removed to save context "
                f"({len(content):,} chars). Re-run the tool if you need it again.]"
            )
            if len(stub) >= len(content):
                continue
            saved += len(content) - len(stub)
            replacements.append((idx, stub))
        if saved < self._PRUNE_MIN_TOTAL_SAVINGS:
            return messages, 0
        new_messages = list(messages)
        for idx, stub in replacements:
            old = messages[idx]
            new_messages[idx] = AgentMessage(
                role=old.role,
                content=stub,
                tool_calls=old.tool_calls,
                tool_call_id=old.tool_call_id,
                name=old.name,
            )
        return new_messages, saved

    async def compact_now(self, instructions: str = "") -> Dict[str, Any]:
        """Summarize earlier turns now without altering transcript history."""
        if self.run_active:
            return {
                "success": False,
                "message": "Wait for the active turn to finish before compacting.",
            }
        if not self._session_manager:
            return {"success": False, "message": "This runtime has no stored context to compact."}
        history = self._session_manager.context_messages()
        user_indices = [index for index, message in enumerate(history) if message.role == "user"]
        if len(user_indices) < 2:
            return {
                "success": False,
                "message": "There is not enough earlier conversation to compact yet.",
            }
        split = user_indices[-1]
        head = [
            AgentMessage(
                role=m.role,
                content=m.content,
                tool_calls=m.tool_calls,
                tool_call_id=m.tool_call_id,
                name=m.tool_name,
            )
            for m in history[:split]
        ]
        from .compaction import compact_history

        summary = await compact_history(
            head, self.gateway, self.config.provider, self.config.model, instructions=instructions
        )
        if not summary:
            return {
                "success": False,
                "message": "The summary request failed; the original context is unchanged.",
            }
        tail_count = len(history) - split
        raw = self._session_manager.get_messages()
        self._session_manager.save_compaction(summary, len(raw) - tail_count)
        self._current_messages = self._load_stored_messages()
        self.config.enable_summarization = True
        return {
            "success": True,
            "message": "Earlier conversation compacted; full history remains available.",
            "session_id": self.session_id,
            "message_count": len(raw),
            "context_messages": len(self._current_messages),
        }

    async def _maybe_summarize(self, messages: List["AgentMessage"]) -> List["AgentMessage"]:
        """Compact or prune messages when context approaches the model's window.

        Strategy:
        1. Derive an adaptive threshold (window - reserve) and kept-recent token
           budget from the model's real context window; bail if under threshold.
        2. When ``SUPERQODE_JEV_CONTEXT`` is shadow or enforce, score old tool
           outputs. Shadow records the decision. Enforce stubs only when that
           cut fits the window; otherwise the summary path below still runs.
        3. Try LLM-backed structured compaction (9-section template). Replace the
           head of history with the summary; keep the system prompt and a
           token-budgeted tail of recent turns intact.
        4. If compaction fails, fall back to mechanical prune-from-front.
        """
        if self.config.tool_contract_version == "silicon-v1" or not self._compaction_active():
            background_compaction.cancel(self)
            return messages

        msg_dicts = [
            {
                "role": m.role,
                "content": _content_for_counting(m.content),
                "tool_calls": m.tool_calls,
                "tool_call_id": m.tool_call_id,
                "name": m.name,
                "reasoning_content": m.reasoning_content,
                "tool_result": m.content if m.role == "tool" else None,
            }
            for m in messages
        ]
        token_count = self.context_manager.count_tokens(msg_dicts)
        threshold, keep_recent, window = self._compaction_budgets()
        speculative = background_compaction.enabled(self)
        if not speculative:
            background_compaction.cancel(self)
        if token_count <= threshold and (
            not speculative
            or token_count < threshold * 0.7
            or getattr(self, "_pending_summary", None)
        ):
            return messages

        # before_compact handler hooks may skip this round (DENY) - e.g. to defer
        # compaction until a logical boundary - while observers can record it.
        from .hooks import AFTER_COMPACT, BEFORE_COMPACT

        lifecycle_ctx = self._lifecycle_context()
        pre = await self.hooks.fire_decision(
            BEFORE_COMPACT,
            lifecycle_ctx,
            token_count,
            threshold,
        )
        if pre.denied:
            background_compaction.cancel(self)
            return messages

        if token_count <= threshold:
            await background_compaction.prepare(self, messages, msg_dicts, keep_recent)
            return messages

        if speculative:
            summary_view = await background_compaction.apply(self, messages, msg_dicts, threshold)
            if summary_view is not None:
                await self.hooks.fire(
                    AFTER_COMPACT, lifecycle_ctx, token_count, summary_view, "background"
                )
                return summary_view

        jev_event: Dict = {}
        from ..systemone.context_prune import context_mode

        if context_mode() != "off":
            try:
                from ..systemone.context_prune import apply_context_prune

                pruned_by_jev, jev_event = await apply_context_prune(
                    self,
                    messages,
                    keep_recent=keep_recent,
                    threshold=threshold,
                )
            except Exception:
                pruned_by_jev, jev_event = messages, {}
        if jev_event.get("applied"):
            messages = pruned_by_jev
            msg_dicts = [
                {
                    "role": m.role,
                    "content": _content_for_counting(m.content),
                    "tool_calls": m.tool_calls,
                    "tool_call_id": m.tool_call_id,
                    "name": m.name,
                    "reasoning_content": m.reasoning_content,
                    "tool_result": m.content if m.role == "tool" else None,
                }
                for m in messages
            ]
            token_count = self.context_manager.count_tokens(msg_dicts)
            if token_count <= threshold:
                if self.on_thinking:
                    await self.on_thinking(
                        "JEV context enforce: stubbed "
                        f"{jev_event.get('stub_count', 0)} old tool outputs "
                        f"({token_count}/{window} tokens)."
                    )
                await self.hooks.fire(
                    AFTER_COMPACT,
                    lifecycle_ctx,
                    token_count,
                    messages,
                    "context_prune",
                )
                return messages
        elif jev_event.get("status") == "success" and jev_event.get("mode") == "shadow":
            if self.on_thinking:
                await self.on_thinking(
                    "JEV context shadow: "
                    f"{jev_event.get('stub_count', 0)} old tool outputs would be stubbed."
                )

        # Stage 1 (free): stub out stale tool outputs older than the protected
        # recent tail. The conversation skeleton (who did what, in what order)
        # survives; only old tool payloads are dropped. No LLM call needed, and
        # when this alone gets us back under threshold we skip summarization -
        # the cheaper outcome for local models.
        # A successful enforce decision already chose which outputs to keep.
        # Blind stubbing here would drop a log Jev said the next turn still needs.
        skip_blind_prune = (
            jev_event.get("mode") == "enforce" and jev_event.get("status") == "success"
        )
        pruned_messages, pruned_chars = (
            (messages, 0)
            if skip_blind_prune
            else self._prune_stale_tool_outputs(messages, msg_dicts, keep_recent)
        )
        if pruned_chars > 0:
            messages = pruned_messages
            msg_dicts = [
                {
                    "role": m.role,
                    "content": _content_for_counting(m.content),
                    "tool_calls": m.tool_calls,
                    "tool_call_id": m.tool_call_id,
                    "name": m.name,
                    "reasoning_content": m.reasoning_content,
                    "tool_result": m.content if m.role == "tool" else None,
                }
                for m in messages
            ]
            token_count = self.context_manager.count_tokens(msg_dicts)
            if token_count <= threshold:
                if self.on_thinking:
                    await self.on_thinking(
                        f"Context pruned: removed {pruned_chars:,} chars of stale tool "
                        f"output ({token_count}/{window} tokens now). No summary needed."
                    )
                await self.hooks.fire(
                    AFTER_COMPACT,
                    lifecycle_ctx,
                    token_count,
                    messages,
                    "tool_prune",
                )
                return messages

        if self.on_thinking:
            await self.on_thinking(
                f"Context management active ({token_count}/{window} tokens). "
                "Compacting earlier turns..."
            )

        from .compaction import compact_history

        # Keep the system prompt, plus a token-budgeted tail of recent turns, and
        # compact everything before that. The tail is sized to the model's window
        # (keep_recent), not a fixed message count, so small local models keep a
        # sensible amount of live context.
        system_prefix = [m for m in messages if m.role == "system"][:1]
        body = (
            [m for m in messages if m.role != "system" or m is not system_prefix[0]]
            if system_prefix
            else list(messages)
        )
        body_dicts = [
            {
                "role": m.role,
                "content": _content_for_counting(m.content),
                "tool_calls": m.tool_calls,
                "tool_call_id": m.tool_call_id,
                "name": m.name,
                "reasoning_content": m.reasoning_content,
                "tool_result": m.content if m.role == "tool" else None,
            }
            for m in body
        ]
        split = self._token_budgeted_split(body, body_dicts, keep_recent)
        # Always compact at least something and keep at least one recent message.
        split = max(1, min(split, len(body) - 1)) if len(body) > 1 else len(body)

        strategy = "prune"
        result_messages: List["AgentMessage"]
        if len(body) > 1 and split >= 1:
            # Image parts must not reach the summarizer as raw data URLs.
            head = [self._strip_image_parts(m) for m in body[:split]]
            tail = body[split:]
            summary = await compact_history(
                head,
                self.gateway,
                self.config.provider,
                self.config.model,
            )
            if summary:
                summary_msg = AgentMessage(
                    role="system",
                    content=f"[Earlier conversation summary]\n\n{summary}",
                )
                result_messages = system_prefix + [summary_msg] + tail
                strategy = "summary"

        if strategy != "summary":
            # Fallback: mechanical prune-from-front (existing path).
            pruned_dicts = self.context_manager.prune_history(msg_dicts)
            result_messages = [
                AgentMessage(
                    role=d["role"],
                    content=d["content"],
                    tool_calls=d.get("tool_calls"),
                    tool_call_id=d.get("tool_call_id"),
                    name=d.get("name"),
                    reasoning_content=d.get("reasoning_content"),
                )
                for d in pruned_dicts
            ]

        await self.hooks.fire(
            AFTER_COMPACT,
            lifecycle_ctx,
            token_count,
            result_messages,
            strategy,
        )
        return result_messages

    def _bound_tool_result(self, name: str, result: ToolResult, *, arguments=None) -> ToolResult:
        """Last-resort output bound for tools that don't self-limit.

        Bash and read_file already size themselves to the model; this guard
        catches everything else (MCP tools, web fetchers, plugins) so a single
        oversized result can never blow out a local model's context. The full
        output is spilled to disk and the model gets a preview plus the path.
        The cap carries some slack so self-limited tools that add a short
        notice after their own truncation aren't truncated twice.
        """
        output = result.output or ""
        from ..harness.core_context import configured_context_policy

        spec = getattr(self.config, "harness_spec", None)
        context_config = (getattr(getattr(spec, "runtime", None), "config", None) or {}).get(
            "context", {}
        )
        policy = configured_context_policy(context_config)
        if policy and len(output) >= policy.min_chars:
            try:
                import hashlib
                from ..harness.context_artifacts import ContextArtifactStore
                from ..harness.context_policy import (
                    ContextCandidate,
                    evidence_preview,
                    reference_excerpt,
                )
                from ..systemone.state import redact_evidence

                store = getattr(self, "_context_artifact_store", None) or ContextArtifactStore(
                    context_config.get("store_path")
                )
                record = store.put(
                    self.session_id,
                    f"invocation:{result.metadata.get('invocation_id', '')}:{hashlib.sha256(output.encode()).hexdigest()}",
                    output,
                    metadata={
                        "tool": name,
                        "arguments": arguments or {},
                        "success": result.success,
                        "upstream_truncated": bool(result.metadata.get("truncated")),
                    },
                )
                self._context_artifact_store = store
                self._ensure_context_chunk_tool()
                result = replace(
                    result, metadata={**result.metadata, "context_reference": record.reference}
                )
                cap = self._tool_output_byte_cap or 100_000
                if policy.mode == "enforce" and len(output.encode()) > cap:
                    excerpt = reference_excerpt(
                        ContextCandidate(
                            0,
                            record.reference,
                            record.digest,
                            evidence_preview(
                                redact_evidence(output),
                                "",
                                min(policy.excerpt_chars, max(100, cap // 4)),
                            ),
                            record.chars,
                            name,
                        )
                    )
                    return ToolResult(
                        result.success,
                        excerpt,
                        result.error,
                        {
                            **result.metadata,
                            "context_reference": record.reference,
                            "loop_truncated": True,
                        },
                    )
            except Exception:
                pass  # Existing bounded-output behavior remains available.
        cap = self._tool_output_byte_cap or 100_000
        limit = int(cap * 1.25) + 512
        if len(output) <= limit:  # cheap pre-check; chars <= bytes
            return result
        from ..tools.output_spill import truncate_with_spill

        bounded, truncated, spill_path = truncate_with_spill(
            output,
            max_bytes=limit,
            label=f"{name} output",
            prefix=(name or "tool")[:24],
            direction="head_tail",
        )
        if not truncated:
            return result
        metadata = dict(result.metadata or {})
        metadata["loop_truncated"] = True
        if spill_path is not None:
            metadata["spilled_to"] = str(spill_path)
        return ToolResult(
            success=result.success,
            output=bounded,
            error=result.error,
            metadata=metadata,
        )

    def _prepare_tool_call(self, tc: Dict) -> Tuple[str, str, Dict[str, Any], Optional[str]]:
        """Extract (name, call_id, args, parse_error) from a raw tool call.

        Arguments go through lenient repair (code fences, Python-dict syntax,
        trailing commas, double-encoded JSON - the usual local-model shapes).
        When they are still unparseable, ``parse_error`` is set and the call
        must NOT be executed - the error is returned to the model instead of
        silently running the tool with empty arguments.
        """
        from .tool_args import parse_tool_arguments

        if not isinstance(tc, dict):
            return "", str(uuid.uuid4()), {}, "Tool call must be an object."
        function = tc.get("function", {}) or {}
        if not isinstance(function, dict):
            function = {}
        tool_name = function.get("name", "") or tc.get("name", "")
        raw_args = function.get("arguments", "{}")
        tool_call_id = tc.get("id", str(uuid.uuid4()))
        if self._is_local_reliability():
            from .local_reliability import repair_arguments
            from superqode.local.diagnostics import counters

            definition = next(
                (d for d in self._get_tool_definitions() if d.name == tool_name), None
            )
            if definition is None:
                return tool_name, tool_call_id, {}, "Tool is not in the active tool list."
            tool_args, parse_error, repaired = repair_arguments(raw_args, definition.parameters)
            if repaired:
                counters("repaired_calls")
            if parse_error is None:
                function["arguments"] = json.dumps(tool_args)
            return tool_name, tool_call_id, tool_args, parse_error
        tool_args, parse_error = parse_tool_arguments(raw_args)
        return tool_name, tool_call_id, tool_args, parse_error

    def _tool_is_read_only(self, name: str) -> bool:
        tool = self.tools.get(name)
        return bool(tool is not None and getattr(tool, "read_only", False))

    @staticmethod
    def _strip_image_parts(msg: "AgentMessage") -> "AgentMessage":
        """Return a text-only copy of a multimodal message (for summarization)."""
        if not isinstance(msg.content, list):
            return msg
        texts = [
            str(part.get("text", ""))
            for part in msg.content
            if isinstance(part, dict) and part.get("type") == "text"
        ]
        texts.append("[image attachment omitted]")
        return AgentMessage(
            role=msg.role,
            content="\n".join(t for t in texts if t),
            tool_calls=msg.tool_calls,
            tool_call_id=msg.tool_call_id,
            name=msg.name,
            reasoning_content=msg.reasoning_content,
        )

    @staticmethod
    def _image_followup_message(result: ToolResult) -> Optional["AgentMessage"]:
        """Build the multimodal user message carrying a view_image attachment.

        Tool-role messages cannot carry image parts on most providers, so the
        image is delivered as a user message immediately after the tool
        result (codex does the same). Not persisted to session storage -
        data URLs are large and reproducible from the file path.
        """
        data_url = (result.metadata or {}).get("image_data_url")
        if not data_url or not result.success:
            return None
        path = (result.metadata or {}).get("image_path", "image")
        return AgentMessage(
            role="user",
            content=[
                {"type": "text", "text": f"[Attached image: {path}]"},
                {"type": "image_url", "image_url": {"url": data_url}},
            ],
        )

    def _observe_execution(self, kind, **data):
        sink = getattr(self, "on_execution_event", None)
        if sink is not None:
            from ..runtime.tool_events import child_scope

            if child := child_scope.get():
                data.setdefault("child_id", child)
            sink(kind, data)

    def _observe_response(self, response, *, maintenance=False):
        usage = getattr(response, "usage", None)
        cost = getattr(response, "cost", None)
        self._observe_execution(
            "compaction_usage" if maintenance else "model_response",
            tokens_in=getattr(usage, "prompt_tokens", None),
            tokens_out=getattr(usage, "completion_tokens", None),
            tokens_cached=getattr(usage, "cached_tokens", None),
            cache_write_tokens=getattr(usage, "cache_write_tokens", None),
            reasoning_tokens=getattr(usage, "reasoning_tokens", None),
            cost_usd=getattr(cost, "total_cost", None)
            if getattr(cost, "currency", "USD") == "USD"
            else None,
        )

    async def _dispatch_observed(self, name, call_id, args, rejected=None):
        from ..runtime.tool_events import invocation
        from inspect import isawaitable

        token = invocation.set(call_id)
        try:
            if self.on_tool_call:
                cb = self.on_tool_call(name, args)
                if isawaitable(cb):
                    await cb
            result = (
                rejected
                if rejected is not None
                else await self._execute_tool(name, args, tool_call_id=call_id)
            )
            if self.on_tool_result:
                cb = self.on_tool_result(name, result)
                if isawaitable(cb):
                    await cb
            return result
        finally:
            invocation.reset(token)

    async def _execute_tool_batch(
        self,
        tool_calls: List[Dict],
    ) -> List[Tuple[str, str, Dict, ToolResult]]:
        """Parse, guard, and execute one assistant turn's tool calls.

        Returns (tool_name, tool_call_id, tool_args, result) tuples in call
        order. Three guards run before any execution:

        - unparseable arguments are answered with corrective feedback instead
          of executing the tool with ``{}``;
        - the doom-loop detector blocks the Nth consecutive identical call and
          raises :class:`DoomLoopAbort` if the model repeats it anyway;
        - the batch only runs concurrently when *every* runnable call is
          read-only - any batch containing a mutating call (edit, write,
          bash, MCP, unknown) runs sequentially in call order so concurrent
          mutations can never race.
        """

        from .loop_guard import DoomLoopAbort
        from .tool_args import invalid_arguments_message

        if self._is_local_reliability():
            from .local_reliability import ToolRetryBudget
            from superqode.local.diagnostics import counters

            parsed = [self._prepare_tool_call(tc) for tc in tool_calls]
            invalid = [row for row in parsed if row[3] is not None]
            if invalid:
                counters("invalid_calls", len(invalid))
                budget = getattr(self, "_local_tool_retry_budget", None)
                if budget is None:
                    budget = self._local_tool_retry_budget = ToolRetryBudget()
                if not budget.correction():
                    counters("retry_limit_hits")
                    raise DoomLoopAbort(
                        "Invalid local tool call after two corrective retries. "
                        "Stopped without executing this tool batch."
                    )
                counters("corrective_retries")
                error = invalid[0][3]
                rejected = []
                for name, call_id, args, _ in parsed:
                    result = ToolResult(
                        success=False,
                        output="",
                        error=f"Batch not executed: {error} Send only listed tools with schema-matching JSON arguments.",
                        metadata={"invalid_arguments": True, "tool": name},
                    )
                    await self._dispatch_observed(name, call_id, args, result)
                    rejected.append((name, call_id, args, result))
                return rejected
            counters("valid_calls", len(parsed))
        else:
            parsed = [self._prepare_tool_call(tc) for tc in tool_calls]

        n = len(tool_calls)
        prepared: List[Tuple[str, str, Dict[str, Any]]] = []
        results: Dict[int, Tuple[str, str, Dict, ToolResult]] = {}

        for i, (tool_name, tool_call_id, tool_args, parse_error) in enumerate(parsed):
            prepared.append((tool_name, tool_call_id, tool_args))
            if parse_error is not None:
                result = ToolResult(
                    success=False,
                    output="",
                    error=invalid_arguments_message(tool_name or "unknown", parse_error),
                    metadata={"invalid_arguments": True, "tool": tool_name},
                )
                await self._dispatch_observed(tool_name, tool_call_id, {}, result)
                results[i] = (tool_name, tool_call_id, {}, result)
                continue

            guard = self._doom_guard
            if guard is not None and guard.threshold > 0:
                if guard.should_abort(tool_name, tool_args):
                    raise DoomLoopAbort(guard.abort_message(tool_name))
                if guard.observe(tool_name, tool_args):
                    result = ToolResult(
                        success=False,
                        output="",
                        error=guard.guidance(tool_name),
                        metadata={"doom_loop": True, "tool": tool_name},
                    )
                    if self.on_thinking:
                        await self.on_thinking(
                            f"Loop guard: blocked repeated identical call to '{tool_name}'."
                        )
                    await self._dispatch_observed(tool_name, tool_call_id, tool_args, result)
                    results[i] = (tool_name, tool_call_id, tool_args, result)

        runnable = [i for i in range(n) if i not in results]

        async def dispatch(i: int) -> None:
            tool_name, tool_call_id, tool_args = prepared[i]
            result = await self._dispatch_observed(tool_name, tool_call_id, tool_args)
            results[i] = (tool_name, tool_call_id, tool_args, result)

        run_parallel = (
            self.parallel_tools
            and len(runnable) > 1
            and all(self._tool_is_read_only(prepared[i][0]) for i in runnable)
        )
        current = -1
        try:
            if run_parallel:
                outcomes = await asyncio.gather(
                    *(dispatch(i) for i in runnable), return_exceptions=True
                )
                approvals = [
                    i
                    for i, outcome in zip(runnable, outcomes)
                    if isinstance(outcome, ToolApprovalRequired)
                ]
                for i, outcome in zip(runnable, outcomes):
                    if isinstance(outcome, DoomLoopAbort):
                        raise outcome
                if approvals:
                    current = approvals[0]
                    raise outcomes[runnable.index(current)]
                for i, outcome in zip(runnable, outcomes):
                    if isinstance(outcome, BaseException):
                        tool_name, tool_call_id, tool_args = prepared[i]
                        results[i] = (
                            tool_name,
                            tool_call_id,
                            tool_args,
                            ToolResult(success=False, output="", error=str(outcome)),
                        )
            else:
                for i in runnable:
                    current = i
                    await dispatch(i)
        except ToolApprovalRequired as pause:
            # Keep what already ran so an approved resume does not lose or
            # repeat those calls, and remember which call is waiting.
            pause.completed = dict(results)
            pause.call_index = current
            raise

        return [results[i] for i in range(n)]

    async def _execute_tools_parallel(
        self,
        tool_calls: List[Dict],
    ) -> List[Tuple[str, str, Dict, ToolResult]]:
        """Back-compat alias for :meth:`_execute_tool_batch`."""
        return await self._execute_tool_batch(tool_calls)

    def _save_approval_continuation(
        self,
        pause: "ToolApprovalRequired",
        *,
        mode: str,
        messages: List["AgentMessage"],
        tool_calls: List[Dict],
        user_message: str,
        iterations: int,
        tool_calls_made: int,
        auto_continues: int = 0,
        fast_chat: bool = False,
        routed_tool_plan: Any = None,
    ) -> None:
        """Keep the paused turn so approving the tool call can resume it."""
        self._approval_continuation = {
            "mode": mode,
            "messages": messages,
            "tool_calls": list(tool_calls or []),
            "completed": dict(getattr(pause, "completed", {}) or {}),
            "call_index": int(getattr(pause, "call_index", -1)),
            "tool_call_id": pause.tool_call_id,
            "user_message": user_message,
            "iterations": iterations,
            "tool_calls_made": tool_calls_made,
            "auto_continues": auto_continues,
            "fast_chat": fast_chat,
            "routed_tool_plan": routed_tool_plan,
        }

    def discard_approval_continuation(self) -> None:
        """Drop paused turn state (used when the paused call is rejected)."""
        self._approval_continuation = None

    async def continue_after_approval(
        self,
        tool_name: str,
        tool_call_id: Optional[str],
        arguments: Dict[str, Any],
        result: ToolResult,
    ) -> Optional[AgentResponse]:
        """Resume a paused turn after its pending tool call was approved and run.

        The approved result (plus any calls from the same turn that already
        ran) is added to the history as tool messages, any remaining calls in
        the turn run next, and the model is called again so it can use the
        output and answer. Returns ``None`` when there is no paused turn to
        resume, so callers can fall back to returning the tool output.
        """
        state = self._approval_continuation
        self._approval_continuation = None
        if not state:
            return None
        if state.get("tool_call_id") and tool_call_id and state["tool_call_id"] != tool_call_id:
            return None
        tool_calls: List[Dict] = state["tool_calls"]
        completed: Dict[int, Tuple[str, str, Dict[str, Any], ToolResult]] = dict(state["completed"])
        index = state.get("call_index", -1)
        if not 0 <= index < len(tool_calls):
            index = next((i for i in range(len(tool_calls)) if i not in completed), -1)
        if index < 0:
            return None
        orig_call = tool_calls[index]
        orig_call_id = str(orig_call.get("id") or tool_call_id or "")
        orig_fn = orig_call.get("function") if isinstance(orig_call.get("function"), dict) else {}
        orig_name = str(orig_fn.get("name") or orig_call.get("name") or tool_name)
        completed[index] = (orig_name, orig_call_id, dict(arguments), result)
        remaining = [i for i in range(len(tool_calls)) if i not in completed]
        if remaining:
            try:
                more = await self._execute_tool_batch([tool_calls[i] for i in remaining])
            except ToolApprovalRequired as pause:
                for position, row in (getattr(pause, "completed", {}) or {}).items():
                    completed[remaining[position]] = row
                position = getattr(pause, "call_index", -1)
                state["completed"] = completed
                state["call_index"] = remaining[position] if 0 <= position < len(remaining) else -1
                state["tool_call_id"] = pause.tool_call_id
                self._approval_continuation = state
                return AgentResponse(
                    content="",
                    messages=state["messages"],
                    tool_calls_made=int(state.get("tool_calls_made") or 0),
                    iterations=int(state.get("iterations") or 0),
                    stopped_reason="needs_approval",
                )
            for position, row in enumerate(more):
                completed[remaining[position]] = row

        messages: List[AgentMessage] = state["messages"]
        tool_calls_made = int(state.get("tool_calls_made") or 0)
        for i in range(len(tool_calls)):
            name, call_id, _args, tool_result = completed[i]
            tool_calls_made += 1
            messages.append(
                AgentMessage(
                    role="tool",
                    content=tool_result.to_message(),
                    tool_call_id=call_id,
                    name=name,
                )
            )
            if self._session_manager:
                self._session_manager.add_tool_result(
                    name, tool_result.to_message(), tool_call_id=call_id
                )
            image_msg = self._image_followup_message(tool_result)
            if image_msg is not None:
                messages.append(image_msg)
        state["tool_calls_made"] = tool_calls_made
        messages[:] = await self._maybe_summarize(messages)

        if state.get("mode") != "stream":
            return await self.run(state["user_message"], _continuation=state)

        self.last_stream_stats = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "total_cost": 0.0,
        }
        self.last_stream_error = ""
        self.last_stream_completed = False
        self._arm_doom_guard()
        chunks: List[str] = []
        self.run_active = True
        try:
            async for chunk in self._run_streaming_loop(
                messages,
                state["user_message"],
                int(state.get("iterations") or 0),
                tool_calls_made,
                int(state.get("auto_continues") or 0),
                bool(state.get("fast_chat")),
            ):
                if chunk:
                    chunks.append(chunk)
        finally:
            background_compaction.cancel(self)
            self.run_active = False
        content = "".join(chunks)
        stats = self.last_stream_stats
        if self._approval_continuation is not None and self._pending_approval:
            stopped_reason = "needs_approval"
        elif self.last_stream_error:
            stopped_reason = "error"
        else:
            stopped_reason = "complete"
        return AgentResponse(
            content=content,
            messages=messages,
            tool_calls_made=tool_calls_made,
            iterations=int(state.get("iterations") or 0),
            stopped_reason=stopped_reason,
            error=self.last_stream_error or None,
            input_tokens=stats.get("prompt_tokens") or None,
            output_tokens=stats.get("completion_tokens") or None,
            total_tokens=stats.get("total_tokens") or None,
            cost_usd=stats.get("total_cost") or None,
        )

    async def run(
        self,
        user_message: str,
        *,
        images=None,
        _continuation: Optional[Dict[str, Any]] = None,
    ) -> AgentResponse:
        """Run the agent loop until completion.

        Args:
            user_message: The user's request
            _continuation: Internal. Paused turn state saved at an approval
                pause; the loop picks up from that history instead of starting
                a new turn.

        Returns:
            AgentResponse with the final result

        Performance: Uses cached message conversion and parallel tool execution.
        """
        fast_chat = self._use_fast_chat_path(user_message)
        # Resolve the real (loaded, for local) context window once so adaptive
        # compaction is sized correctly from the first turn. Obvious local chat
        # prompts skip this probe so a simple "hello" doesn't block on setup
        # work meant for coding-agent turns.
        if not fast_chat:
            await self._ensure_context_window()
        self._arm_doom_guard()

        from .hooks import SESSION_START, STOP, USER_PROMPT_SUBMIT

        lifecycle_ctx = self._lifecycle_context()
        usage_input_tokens = 0
        usage_output_tokens = 0
        usage_total_tokens = 0
        usage_cached_tokens = 0
        usage_cost = 0.0
        usage_seen = False
        cost_seen = False
        cost_currency = "USD"

        def _record_gateway_usage(gateway_response) -> None:
            nonlocal usage_input_tokens
            nonlocal usage_output_tokens
            nonlocal usage_total_tokens
            nonlocal usage_cached_tokens
            nonlocal usage_cost
            nonlocal usage_seen
            nonlocal cost_seen
            nonlocal cost_currency
            usage = getattr(gateway_response, "usage", None)
            if usage is not None:
                prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
                completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
                total_tokens = int(getattr(usage, "total_tokens", 0) or 0)
                cached_tokens = int(getattr(usage, "cached_tokens", 0) or 0)
                if total_tokens <= 0:
                    total_tokens = prompt_tokens + completion_tokens
                usage_input_tokens += prompt_tokens
                usage_output_tokens += completion_tokens
                usage_total_tokens += total_tokens
                usage_cached_tokens += max(0, cached_tokens)
                usage_seen = True
            cost = getattr(gateway_response, "cost", None)
            if cost is not None:
                input_cost = float(getattr(cost, "input_cost", 0.0) or 0.0)
                output_cost = float(getattr(cost, "output_cost", 0.0) or 0.0)
                total_cost = float(getattr(cost, "total_cost", 0.0) or 0.0)
                if total_cost == 0.0 and (input_cost or output_cost):
                    total_cost = input_cost + output_cost
                usage_cost += total_cost
                cost_currency = str(getattr(cost, "currency", None) or cost_currency or "USD")
                cost_seen = True

        async def _finish(response: AgentResponse) -> AgentResponse:
            background_compaction.cancel(self)
            if usage_seen:
                response.input_tokens = (
                    usage_input_tokens if response.input_tokens is None else response.input_tokens
                )
                response.output_tokens = (
                    usage_output_tokens
                    if response.output_tokens is None
                    else response.output_tokens
                )
                response.total_tokens = (
                    usage_total_tokens if response.total_tokens is None else response.total_tokens
                )
                if usage_cached_tokens > 0 and response.cached_tokens is None:
                    response.cached_tokens = usage_cached_tokens
            if cost_seen:
                response.cost_usd = usage_cost if response.cost_usd is None else response.cost_usd
                response.cost_currency = (
                    cost_currency if response.cost_currency is None else response.cost_currency
                )
            self.run_active = False
            if response.stopped_reason == "complete" and response.content:
                # Non-streaming turns must retain the final answer as well as
                # user messages and tool results for resume and fork context.
                if self._session_manager:
                    self._session_manager.add_assistant_message(response.content)
            await self.hooks.fire(STOP, self._lifecycle_context(), response)
            # Opt-in automatic memory extraction, off the hot path.
            try:
                from .auto_memory import auto_memory_enabled, extract_session_memories

                if auto_memory_enabled() and response.stopped_reason == "complete":
                    self._auto_memory_task = asyncio.create_task(
                        extract_session_memories(
                            list(response.messages),
                            self.gateway,
                            self.config.provider,
                            self.config.model,
                            self.config.working_directory,
                        )
                    )
            except Exception:
                pass
            return response

        if _continuation is None:
            # A fresh turn discards any continuation left by an abandoned pause.
            self._approval_continuation = None

        if not self._session_started:
            self._session_started = True
            await self.hooks.fire(SESSION_START, lifecycle_ctx, user_message)

        # user_prompt_submit handler hooks may block a prompt outright (DENY),
        # e.g. policy filters. Deny returns immediately without calling the model.
        # A resumed turn already passed this check when it started.
        submit = (
            None
            if _continuation is not None
            else await self.hooks.fire_decision(USER_PROMPT_SUBMIT, lifecycle_ctx, user_message)
        )
        if submit is not None and submit.denied:
            return await _finish(
                AgentResponse(
                    content=submit.message or "Prompt blocked by policy.",
                    messages=[],
                    tool_calls_made=0,
                    iterations=0,
                    stopped_reason="blocked",
                )
            )

        messages: List[AgentMessage] = []

        if _continuation is not None:
            fast_chat = bool(_continuation.get("fast_chat"))
            messages = _continuation["messages"]
        elif fast_chat:
            messages.append(self._fast_chat_system_message())
        # Add system message if we have one
        elif self.system_prompt:
            messages.append(AgentMessage(role="system", content=self._system_prompt_for_run()))

        if not fast_chat and _continuation is None:
            messages.extend(self._load_stored_messages())

        if _continuation is None:
            # Add user message
            from superqode.image_input import image_message

            messages.append(
                AgentMessage(role="user", content=image_message(user_message, images or []))
            )

            # Save to session storage if enabled
            if self._session_manager:
                self._session_manager.add_user_message(user_message)

        tool_calls_made = int((_continuation or {}).get("tool_calls_made") or 0)
        iterations = int((_continuation or {}).get("iterations") or 0)
        unexecuted_tool_intent_retries = 0
        max_unexecuted_tool_intent_retries = 1 if self.config.loop_policy.semantic_tool_retry else 0
        auto_continues = 0
        length_parts: List[str] = []
        rubric_rounds = 0
        rubric_result = None

        # Route once and hold the result for the entire turn. This keeps the
        # schema prefix byte-stable across model steps and preserves provider
        # prompt-cache reuse. Shadow mode records the same plan without
        # changing the catalogue sent to the model.
        routed_tool_plan = (_continuation or {}).get("routed_tool_plan")
        if not fast_chat and self.tool_router is not None and _continuation is None:
            initial_tool_defs = self._get_tool_definitions()
            routed_tool_plan = await self.tool_router.plan(user_message, initial_tool_defs)
            self.last_tool_routing_plan = routed_tool_plan
            if self.on_thinking:
                if routed_tool_plan.status == "ok":
                    await self.on_thinking(
                        "JEV tools "
                        f"{len(routed_tool_plan.original)}→{len(routed_tool_plan.selected)} "
                        f"({routed_tool_plan.mode}, {routed_tool_plan.latency_ms}ms)"
                    )
                elif routed_tool_plan.status == "fail_open":
                    await self.on_thinking("JEV tool routing failed open; using all tools")

        # Emit initial processing log
        if self.on_thinking:
            await self.on_thinking("Processing request...")

        self.run_active = True

        # Always send tools if available - let malformed tool call handling deal with issues
        # This ensures models always get the full context and we handle malformed responses gracefully
        # max_iterations <= 0 means unlimited (loop until the model stops)
        _cap = self.config.max_iterations
        while _cap <= 0 or iterations < _cap:
            if self._cancelled:
                return await _finish(
                    AgentResponse(
                        content="",
                        messages=messages,
                        tool_calls_made=tool_calls_made,
                        iterations=iterations,
                        stopped_reason="cancelled",
                    )
                )

            budget_msg = self._session_budget_exceeded(usage_total_tokens, usage_cost)
            if budget_msg is not None:
                if self.on_thinking:
                    await self.on_thinking(budget_msg)
                return await _finish(
                    AgentResponse(
                        content=budget_msg,
                        messages=messages,
                        tool_calls_made=tool_calls_made,
                        iterations=iterations,
                        stopped_reason="budget_exceeded",
                        error=budget_msg,
                    )
                )

            iterations += 1
            self._current_iteration = iterations
            turn_tool_results: List[ToolResult] = []

            # Inject any steering messages queued while the agent was working.
            self._current_messages = messages  # live view for get_context_remaining
            drained = self._drain_steering(messages)
            if drained and self.on_thinking:
                await self.on_thinking(
                    f"Steering: picked up {len(drained)} queued user message(s)."
                )
            messages = self._refresh_opt_in_instructions(messages)
            model_messages = await self._prepare_host_context(messages)

            # Tool definitions are per-iteration: tool_search may have
            # activated deferred tools since the last call.
            tool_defs = [] if fast_chat else self._get_tool_definitions()
            if routed_tool_plan is not None:
                tool_defs = self.tool_router.apply(tool_defs, routed_tool_plan)
            tool_defs = self._include_context_chunk_tool(tool_defs)

            # Emit iteration log
            if self.on_thinking:
                await self.on_thinking(
                    f"Calling model {self.config.provider}/{self.config.model}... (iteration {iterations})"
                )

            # PERFORMANCE: Use cached message conversion. Reminders ride along
            # on the request only - they are not part of stored history.
            request_messages = model_messages
            if not fast_chat:
                request_messages = model_messages + self._collect_reminder_messages(
                    iterations, user_message
                )
            gateway_messages = self._convert_messages(request_messages)

            # Plan mode: disable tools so model only analyzes/plans without executing
            tools_to_send = None
            if not self.config.plan_mode and not self._prompt_tool_mode():
                tools_to_send = (
                    tool_defs
                    if _should_send_tools(
                        self.config.provider,
                        self.config.model,
                        user_message,
                        tool_defs,
                    )
                    else None
                )
            elif self.on_thinking:
                await self.on_thinking("Plan Mode: Analyzing without executing tools...")

            # Call the model
            from .hooks import (
                AFTER_LLM_CALL,
                BEFORE_LLM_CALL,
            )

            lifecycle_ctx = self._lifecycle_context()
            await self.hooks.fire(BEFORE_LLM_CALL, lifecycle_ctx, messages, tools_to_send)
            try:
                self._record_request_payload(gateway_messages, tools_to_send)
                reply_limit = self._bounded_max_tokens(gateway_messages, tools_to_send)
                response = await self.gateway.chat_completion(
                    messages=gateway_messages,
                    model=self.config.model,
                    provider=self.config.provider,
                    tools=tools_to_send,
                    temperature=self.config.temperature,
                    max_tokens=reply_limit,
                    reasoning_effort=self.config.reasoning_effort,
                    **self._profile_kwargs(),
                )
            except Exception as e:
                return await _finish(
                    AgentResponse(
                        content="",
                        messages=messages,
                        tool_calls_made=tool_calls_made,
                        iterations=iterations,
                        stopped_reason="error",
                        error=str(e),
                    )
                )
            self._observe_response(response)
            _record_gateway_usage(response)
            await self.hooks.fire(AFTER_LLM_CALL, lifecycle_ctx, response)

            # Extract thinking content if available
            if response.thinking_content and self.on_thinking:
                await self.on_thinking(f"[Extended Thinking]\n{response.thinking_content}")

            # Emit response received log
            if self.on_thinking and response.usage:
                total_tokens = response.usage.total_tokens or 0
                await self.on_thinking(f"Received response ({total_tokens} tokens)")

            # Extract content - handle None/empty cases
            response_content = response.content if response.content is not None else ""

            # Prompt-tool mode: lift <tool_call> blocks out of the text into
            # standard tool calls (no-op when native calls are present).
            response_content, response.tool_calls = self._extract_prompt_tool_calls(
                response_content, response.tool_calls
            )

            # Fast-chat turns must never run tools  -  even if the model invents
            # tool calls (common with strong coding models + explore-the-repo
            # system prompts). "Hello" on Grok subscription used to scan the
            # tree for minutes this way. Only gate on fast_chat: plan mode has
            # its own blocker, prompt-tool mode sends tools via the prompt
            # (tools_to_send is None there), and unknown-tool calls must still
            # flow through normal processing so hooks fire.
            if response.tool_calls and fast_chat:
                if self.on_thinking:
                    await self.on_thinking(
                        "Ignoring tool calls on a simple chat turn (no repo scan)."
                    )
                response.tool_calls = None

            # Check for empty responses from models that should respond
            if not response_content.strip() and not response.tool_calls:
                # Model returned empty content with no tool calls - this is likely a problem
                # Provide a helpful error message instead of empty content
                response_content = _empty_response_notice(self.config.provider, self.config.model)

            # Check for tool calls
            if response.tool_calls:
                # Check if tool calls look malformed (common with local models)
                if not self._is_local_reliability() and _is_malformed_tool_call_response(
                    response_content, response.tool_calls
                ):
                    # For malformed tool calls, try to extract text from content
                    # or if it's a simple query, just return the content as-is
                    content = response_content

                    # Try to extract text from JSON if content is JSON
                    if content.strip().startswith("{"):
                        try:
                            parsed = json.loads(content)
                            if isinstance(parsed, dict):
                                # Try common fields that might contain the answer
                                extracted = (
                                    parsed.get("message")
                                    or parsed.get("content")
                                    or parsed.get("text")
                                    or parsed.get("response")
                                    or str(parsed)
                                )
                                if isinstance(extracted, dict):
                                    extracted = extracted.get("content", str(extracted))
                                content = str(extracted) if extracted else content
                        except (json.JSONDecodeError, AttributeError):
                            pass

                    # If we have content, return it (ignore malformed tool calls)
                    if content.strip():
                        return await _finish(
                            AgentResponse(
                                content=content,
                                messages=messages,
                                tool_calls_made=tool_calls_made,
                                iterations=iterations,
                                stopped_reason="complete",
                            )
                        )

                    # No content extracted - continue to normal tool call handling
                    # (might be a false positive on malformed detection)

                # Add assistant message with tool calls
                messages.append(
                    AgentMessage(
                        role="assistant",
                        content=response_content,
                        tool_calls=response.tool_calls,
                        reasoning_content=response.thinking_content,
                    )
                )

                # Save to session storage
                if self._session_manager:
                    self._session_manager.add_assistant_message(
                        response_content, response.tool_calls
                    )

                # Emit tool execution log
                if self.on_thinking:
                    tool_count = len(response.tool_calls)
                    await self.on_thinking(
                        f"Executing {tool_count} tool call{'s' if tool_count != 1 else ''}..."
                    )

                # Execute the turn's tool calls. The batch executor handles
                # argument repair, doom-loop guarding, and only parallelizes
                # when every call is read-only (mutations run in call order).
                from .loop_guard import DoomLoopAbort

                try:
                    results = await self._execute_tool_batch(response.tool_calls)
                except ToolApprovalRequired as pause:
                    self._save_approval_continuation(
                        pause,
                        mode="run",
                        messages=messages,
                        tool_calls=response.tool_calls,
                        user_message=user_message,
                        iterations=iterations,
                        tool_calls_made=tool_calls_made,
                        auto_continues=auto_continues,
                        fast_chat=fast_chat,
                        routed_tool_plan=routed_tool_plan,
                    )
                    return await _finish(
                        AgentResponse(
                            content="",
                            messages=messages,
                            tool_calls_made=tool_calls_made,
                            iterations=iterations,
                            stopped_reason="needs_approval",
                        )
                    )
                except DoomLoopAbort as abort:
                    if self.on_thinking:
                        await self.on_thinking(str(abort))
                    return await _finish(
                        AgentResponse(
                            content=str(abort),
                            messages=messages,
                            tool_calls_made=tool_calls_made,
                            iterations=iterations,
                            stopped_reason="loop_detected",
                            error=str(abort),
                        )
                    )
                for tool_name, tool_call_id, tool_args, result in results:
                    tool_calls_made += 1
                    turn_tool_results.append(result)
                    messages.append(
                        AgentMessage(
                            role="tool",
                            content=result.to_message(),
                            tool_call_id=tool_call_id,
                            name=tool_name,
                        )
                    )
                    if self._session_manager:
                        self._session_manager.add_tool_result(
                            tool_name, result.to_message(), tool_call_id=tool_call_id
                        )
                    image_msg = self._image_followup_message(result)
                    if image_msg is not None:
                        messages.append(image_msg)

                # Per-turn aggregate diff: one summary line per turn, full
                # diff retained for consumers.
                from ..tools.diff_utils import summarize_turn_changes

                turn_summary, turn_diff = summarize_turn_changes(turn_tool_results)
                self.last_turn_diff = turn_diff
                if turn_summary and self.on_thinking:
                    await self.on_thinking(turn_summary)

                # Emit iteration complete log
                if self.on_thinking:
                    await self.on_thinking(f"Iteration {iterations} complete")

                from .hooks import AFTER_TURN_COMPLETE

                await self.hooks.fire(
                    AFTER_TURN_COMPLETE,
                    lifecycle_ctx,
                    response,
                    turn_tool_results,
                )

                # Adaptive context compaction (on by default; the helper checks
                # the model window and decides whether to act).
                messages = await self._maybe_summarize(messages)

            else:
                # No tool calls. If the output was cut at the max-token limit,
                # ask the model to continue from where it stopped (bounded).
                auto_continue_limit = min(
                    max(0, self.config.max_auto_continues),
                    max(0, self.config.loop_policy.auto_continue_limit),
                )
                if response.finish_reason == "length" and auto_continues < auto_continue_limit:
                    auto_continues += 1
                    length_parts.append(response_content)
                    messages.append(AgentMessage(role="assistant", content=response_content))
                    messages.append(
                        AgentMessage(
                            role="user",
                            content=(
                                "Your previous message was cut off at the output-token "
                                "limit. Continue from exactly where it stopped. Do not "
                                "repeat any text you already produced."
                            ),
                        )
                    )
                    if self.on_thinking:
                        await self.on_thinking(
                            f"Output hit the token limit; auto-continuing ({auto_continues}/{auto_continue_limit})..."
                        )
                    continue

                # No tool calls - return the response content
                if (
                    tools_to_send
                    and _looks_like_unexecuted_tool_intent(response_content)
                    and unexecuted_tool_intent_retries < max_unexecuted_tool_intent_retries
                ):
                    unexecuted_tool_intent_retries += 1
                    messages.append(AgentMessage(role="assistant", content=response_content))
                    messages.append(
                        AgentMessage(
                            role="user",
                            content=(
                                "You described using tools, but no tool call was emitted. "
                                "Call the appropriate tool now. Do not narrate the tool use."
                            ),
                        )
                    )
                    if self.on_thinking:
                        await self.on_thinking(
                            "Model described tool use without calling a tool; retrying."
                        )
                    continue
                if (
                    tools_to_send
                    and _looks_like_unexecuted_tool_intent(response_content)
                    and self.on_thinking
                ):
                    await self.on_thinking(
                        "Model still described tool use without calling a tool; returning response."
                    )
                # User steered while the model was finishing: keep the turn
                # going with the queued message(s) instead of returning.
                if self.steering_pending():
                    messages.append(AgentMessage(role="assistant", content=response_content))
                    if self._session_manager and response_content.strip():
                        self._session_manager.add_assistant_message(response_content)
                    continue

                # Rubric self-grading: a separate grader judges the final
                # answer; needs_revision feedback re-enters the loop.
                if self.config.rubric and rubric_rounds < max(0, self.config.max_rubric_rounds):
                    from .rubric import grade_against_rubric

                    rubric_evidence = {}
                    verdict, feedback = await grade_against_rubric(
                        messages,
                        response_content,
                        self.config.rubric,
                        self.gateway,
                        self.config.provider,
                        self.config.model,
                        spec=self.config.harness_spec,
                        on_result=lambda result: rubric_evidence.update(result),
                    )
                    rubric_result = {**rubric_evidence, "verdict": verdict, "feedback": feedback}
                    if verdict == "needs_revision" and feedback:
                        rubric_rounds += 1
                        if self.on_thinking:
                            await self.on_thinking(
                                f"Rubric review: needs revision (round {rubric_rounds}/{self.config.max_rubric_rounds}) - {feedback[:120]}"
                            )
                        messages.append(AgentMessage(role="assistant", content=response_content))
                        messages.append(
                            AgentMessage(
                                role="user",
                                content=(
                                    "[rubric review] Your work does not yet satisfy the "
                                    f"rubric. Reviewer feedback:\n{feedback}\n"
                                    "Revise your work to address this, then give your final answer."
                                ),
                            )
                        )
                        continue
                    if verdict in {"failed", "ungraded"} and self.on_thinking:
                        await self.on_thinking(f"Rubric review: {verdict} - {feedback[:120]}")

                if self.config.rubric and rubric_rounds >= max(0, self.config.max_rubric_rounds):
                    rubric_result = {"verdict": "ungraded", "reason": "Rubric round limit reached"}
                if self.on_thinking:
                    await self.on_thinking("Response complete")
                from .hooks import AFTER_TURN_COMPLETE

                await self.hooks.fire(
                    AFTER_TURN_COMPLETE,
                    lifecycle_ctx,
                    response,
                    turn_tool_results,
                )
                final = AgentResponse(
                    content=(
                        "".join(length_parts + [response_content])
                        if length_parts
                        else response_content
                    ),
                    messages=messages,
                    tool_calls_made=tool_calls_made,
                    iterations=iterations,
                    stopped_reason="complete",
                    rubric_result=rubric_result,
                )
                return await _finish(final)

        # Hit max iterations (only reachable when a positive cap is configured)
        if self.on_thinking:
            await self.on_thinking(f"Reached maximum iterations ({self.config.max_iterations})")
        return await _finish(
            AgentResponse(
                content="",
                messages=messages,
                tool_calls_made=tool_calls_made,
                iterations=iterations,
                stopped_reason="max_iterations",
                error=f"Reached maximum iterations ({self.config.max_iterations})",
            )
        )

    async def run_streaming(
        self,
        user_message: str,
        *,
        images=None,
    ) -> AsyncIterator[str]:
        """Run the agent loop with streaming output.

        Yields text chunks as they come from the model.
        Tool calls are executed between chunks.

        Performance: Uses cached message conversion and parallel tool execution.
        """
        # Per-run usage is exposed after the async iterator is exhausted so
        # PureMode/TUI callers can render real provider token counts without
        # changing the public text-chunk streaming contract.
        self.last_stream_stats = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "total_cost": 0.0,
        }
        self.last_stream_error = ""
        self.last_stream_completed = False
        # A fresh turn discards any continuation left by an abandoned pause.
        self._approval_continuation = None

        fast_chat = self._use_fast_chat_path(user_message)
        # Resolve the real (loaded, for local) context window once so adaptive
        # compaction in this streaming run is sized correctly. Obvious local
        # chat prompts skip this probe for first-token latency.
        if not fast_chat:
            await self._ensure_context_window()
        self._arm_doom_guard()

        messages: List[AgentMessage] = []

        if fast_chat:
            messages.append(self._fast_chat_system_message())
        elif self.system_prompt:
            messages.append(AgentMessage(role="system", content=self._system_prompt_for_run()))

        if not fast_chat:
            messages.extend(self._load_stored_messages())

        from superqode.image_input import image_message

        messages.append(
            AgentMessage(role="user", content=image_message(user_message, images or []))
        )
        if self._session_manager:
            self._session_manager.add_user_message(user_message)

        iterations = 0
        tool_calls_made = 0
        auto_continues = 0

        # Emit initial processing log
        if self.on_thinking:
            await self.on_thinking("Processing request...")

        self.run_active = True

        try:
            async for chunk in self._run_streaming_loop(
                messages, user_message, iterations, tool_calls_made, auto_continues, fast_chat
            ):
                yield chunk
        finally:
            background_compaction.cancel(self)
            self.run_active = False

    async def _run_streaming_loop(
        self,
        messages: List["AgentMessage"],
        user_message: str,
        iterations: int,
        tool_calls_made: int,
        auto_continues: int,
        fast_chat: bool = False,
    ) -> AsyncIterator[str]:
        def record_usage(response_or_chunk) -> None:
            usage = getattr(response_or_chunk, "usage", None)
            if usage is not None:
                prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
                completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
                total_tokens = int(getattr(usage, "total_tokens", 0) or 0)
                if total_tokens <= 0:
                    total_tokens = prompt_tokens + completion_tokens
                self.last_stream_stats["prompt_tokens"] += prompt_tokens
                self.last_stream_stats["completion_tokens"] += completion_tokens
                self.last_stream_stats["total_tokens"] += total_tokens

            cost = getattr(response_or_chunk, "cost", None)
            if cost is not None:
                total_cost = float(getattr(cost, "total_cost", 0.0) or 0.0)
                if total_cost == 0.0:
                    total_cost = float(getattr(cost, "input_cost", 0.0) or 0.0) + float(
                        getattr(cost, "output_cost", 0.0) or 0.0
                    )
                self.last_stream_stats["total_cost"] += total_cost

        _cap = self.config.max_iterations
        while _cap <= 0 or iterations < _cap:
            # Check for cancellation
            if self._cancelled:
                if self.on_thinking:
                    await self.on_thinking("Operation cancelled by user")
                return

            budget_msg = self._session_budget_exceeded(
                int(self.last_stream_stats.get("total_tokens", 0) or 0),
                float(self.last_stream_stats.get("total_cost", 0.0) or 0.0),
            )
            if budget_msg is not None:
                if self.on_thinking:
                    await self.on_thinking(budget_msg)
                yield f"\n\n[{budget_msg}]"
                return

            iterations += 1

            # Inject any steering messages queued while the agent was working.
            self._current_messages = messages  # live view for get_context_remaining
            drained = self._drain_steering(messages)
            if drained and self.on_thinking:
                await self.on_thinking(
                    f"Steering: picked up {len(drained)} queued user message(s)."
                )
            messages = self._refresh_opt_in_instructions(messages)
            model_messages = await self._prepare_host_context(messages)

            # Tool definitions are per-iteration: tool_search may have
            # activated deferred tools since the last call.
            tool_defs = [] if fast_chat else self._get_tool_definitions()
            tool_defs = self._include_context_chunk_tool(tool_defs)

            # Emit iteration log
            if self.on_thinking:
                await self.on_thinking(
                    f"Calling model {self.config.provider}/{self.config.model}... (iteration {iterations})"
                )

            # PERFORMANCE: Use cached message conversion. Reminders ride along
            # on the request only - they are not part of stored history.
            request_messages = model_messages
            if not fast_chat:
                request_messages = model_messages + self._collect_reminder_messages(
                    iterations, user_message
                )
            gateway_messages = self._convert_messages(request_messages)

            tools_to_send = None
            if not self.config.plan_mode and not self._prompt_tool_mode():
                tools_to_send = (
                    tool_defs
                    if _should_send_tools(
                        self.config.provider,
                        self.config.model,
                        user_message,
                        tool_defs,
                    )
                    else None
                )
            elif self.on_thinking:
                await self.on_thinking("Plan Mode: Analyzing without executing tools...")

            # Stream response
            full_content = ""
            tool_calls = []
            streamed_tool_calls = _StreamedToolCalls()
            had_content = False
            stream_finish_reason: Optional[str] = None
            stream_usage_chunk = None

            # Buffer for accumulating thinking content chunks
            # Local models stream thinking in tiny pieces - accumulate for readable display
            thinking_buffer = ""
            full_thinking_content = ""
            emitted_first_thinking = False
            import time as _time

            last_thinking_emit = _time.time()
            reply_limit = self._bounded_max_tokens(gateway_messages, tools_to_send)

            try:
                self._record_request_payload(gateway_messages, tools_to_send)
                async for chunk in self.gateway.stream_completion(
                    messages=gateway_messages,
                    model=self.config.model,
                    provider=self.config.provider,
                    tools=tools_to_send,
                    temperature=self.config.temperature,
                    max_tokens=reply_limit,
                    reasoning_effort=self.config.reasoning_effort,
                    **self._profile_kwargs(),
                ):
                    # Check for cancellation during streaming
                    if self._cancelled:
                        if self.on_thinking:
                            await self.on_thinking("Operation cancelled by user")
                        return

                    # Handle thinking content if available - BUFFER for readable display
                    if chunk.thinking_content:
                        full_thinking_content += chunk.thinking_content
                        thinking_buffer += chunk.thinking_content
                        current_time = _time.time()

                        # Emit thinking content when:
                        # 1. Buffer has a complete sentence (ends with . ? ! or newline)
                        # 2. Buffer exceeds 200 chars (long enough to be readable)
                        # 3. 500ms has passed since last emit (prevent stale buffer)
                        should_emit = (
                            (not emitted_first_thinking and len(thinking_buffer.strip()) >= 8)
                            or thinking_buffer.rstrip().endswith((".", "?", "!", "\n"))
                            or len(thinking_buffer) > 200
                            or (
                                current_time - last_thinking_emit > 0.5
                                and len(thinking_buffer) > 20
                            )
                        )

                        if should_emit and self.on_thinking and thinking_buffer.strip():
                            await self.on_thinking(thinking_buffer.strip())
                            thinking_buffer = ""
                            emitted_first_thinking = True
                            last_thinking_emit = current_time

                    if chunk.content:
                        full_content += chunk.content
                        had_content = True
                        yield chunk.content

                    if chunk.tool_calls:
                        streamed_tool_calls.add(chunk.tool_calls)

                    if chunk.finish_reason:
                        stream_finish_reason = chunk.finish_reason

                    # OpenAI-compatible streams normally attach usage to the
                    # final chunk. Keep the latest value and count it once per
                    # provider request rather than once per emitted text chunk.
                    if chunk.usage is not None or chunk.cost is not None:
                        stream_usage_chunk = chunk

                # Deltas only become whole tool calls once the stream ends.
                # A stream that raises leaves them here unread, so the
                # non-streaming retry below starts from complete calls rather
                # than extending half-merged fragments.
                tool_calls.extend(streamed_tool_calls.finalize())

                self._observe_response(stream_usage_chunk)
                if stream_usage_chunk is not None:
                    record_usage(stream_usage_chunk)

                # Flush any remaining thinking content after streaming completes
                if thinking_buffer.strip() and self.on_thinking:
                    await self.on_thinking(thinking_buffer.strip())
                    thinking_buffer = ""

            except Exception as e:
                if isinstance(
                    e,
                    (InvalidRequestError, AuthenticationError, ModelNotFoundError, RateLimitError),
                ):
                    self.last_stream_error = str(e)
                    yield f"\n\n[Error: {type(e).__name__}] {e}"
                    return
                # Flush thinking buffer before handling error
                if thinking_buffer.strip() and self.on_thinking:
                    await self.on_thinking(thinking_buffer.strip())
                # Streaming can fail for some provider/model combinations even when
                # a non-streaming request would succeed. Retry once before failing.
                try:
                    if self.on_thinking:
                        await self.on_thinking(
                            "Streaming failed; retrying once with non-streaming completion..."
                        )
                    fallback = await self.gateway.chat_completion(
                        messages=gateway_messages,
                        model=self.config.model,
                        provider=self.config.provider,
                        tools=tools_to_send,
                        temperature=self.config.temperature,
                        max_tokens=reply_limit,
                        reasoning_effort=self.config.reasoning_effort,
                        **self._profile_kwargs(),
                    )
                    self._observe_response(fallback)
                    record_usage(fallback)
                    if fallback.tool_calls:
                        tool_calls.extend(fallback.tool_calls)
                    if fallback.thinking_content:
                        full_thinking_content = fallback.thinking_content
                    if fallback.content and fallback.content.strip():
                        full_content = fallback.content
                        yield fallback.content
                        had_content = True
                    elif not fallback.tool_calls:
                        raise RuntimeError("Fallback completion returned no content")
                except Exception:
                    error_msg = str(e)
                    error_type = type(e).__name__
                    # Yield original streaming error for maximum transparency
                    self.last_stream_error = error_msg
                    yield f"\n\n[Error: {error_type}] {error_msg}"
                    full_content = f"[Error: {error_type}] {error_msg}"
                    return

            # Some providers may return an empty stream even when the request succeeded.
            # Retry once with non-streaming completion so users still get a response.
            if not full_content.strip() and not tool_calls:
                if self.on_thinking:
                    await self.on_thinking(
                        "No streamed text received; retrying once with non-streaming completion..."
                    )
                try:
                    fallback = await self.gateway.chat_completion(
                        messages=gateway_messages,
                        model=self.config.model,
                        provider=self.config.provider,
                        tools=tools_to_send,
                        temperature=self.config.temperature,
                        max_tokens=reply_limit,
                        reasoning_effort=self.config.reasoning_effort,
                        **self._profile_kwargs(),
                    )
                    self._observe_response(fallback)
                    record_usage(fallback)
                    if fallback.tool_calls:
                        tool_calls.extend(fallback.tool_calls)
                    if fallback.thinking_content:
                        full_thinking_content = fallback.thinking_content
                    if fallback.content and fallback.content.strip():
                        full_content = fallback.content
                        yield fallback.content
                        had_content = True
                except Exception as e:
                    error_msg = str(e)
                    error_type = type(e).__name__
                    self.last_stream_error = error_msg
                    yield f"\n\n[Error: {error_type}] {error_msg}"
                    return

            # Prompt-tool mode: lift <tool_call> blocks out of the streamed
            # text into standard tool calls (no-op when native calls arrived).
            full_content, extracted_calls = self._extract_prompt_tool_calls(
                full_content, tool_calls or None
            )
            tool_calls = extracted_calls or []

            # Never execute tools on fast-chat turns (subscription "Hello" must
            # not kick off a multi-minute repo scan). fast_chat only  -  plan and
            # prompt-tool modes handle their own tool-call flow.
            if tool_calls and fast_chat:
                if self.on_thinking:
                    await self.on_thinking(
                        "Ignoring tool calls on a simple chat turn (no repo scan)."
                    )
                tool_calls = []

            # Handle tool calls
            if tool_calls:
                messages.append(
                    AgentMessage(
                        role="assistant",
                        content=full_content,
                        tool_calls=tool_calls,
                        reasoning_content=full_thinking_content or None,
                    )
                )
                if self._session_manager:
                    self._session_manager.add_assistant_message(full_content, tool_calls)

                # Emit tool execution log
                if self.on_thinking:
                    tool_count = len(tool_calls)
                    await self.on_thinking(
                        f"Executing {tool_count} tool call{'s' if tool_count != 1 else ''}..."
                    )

                # Execute the turn's tool calls. The batch executor handles
                # argument repair, doom-loop guarding, and only parallelizes
                # when every call is read-only (mutations run in call order).
                from .loop_guard import DoomLoopAbort

                try:
                    results = await self._execute_tool_batch(tool_calls)
                except ToolApprovalRequired as pause:
                    self._save_approval_continuation(
                        pause,
                        mode="stream",
                        messages=messages,
                        tool_calls=tool_calls,
                        user_message=user_message,
                        iterations=iterations,
                        tool_calls_made=tool_calls_made,
                        auto_continues=auto_continues,
                        fast_chat=fast_chat,
                    )
                    return
                except DoomLoopAbort as abort:
                    if self.on_thinking:
                        await self.on_thinking(str(abort))
                    yield f"\n\n[{abort}]"
                    return
                for tool_name, tool_call_id, tool_args, result in results:
                    tool_calls_made += 1
                    messages.append(
                        AgentMessage(
                            role="tool",
                            content=result.to_message(),
                            tool_call_id=tool_call_id,
                            name=tool_name,
                        )
                    )
                    if self._session_manager:
                        self._session_manager.add_tool_result(
                            tool_name, result.to_message(), tool_call_id=tool_call_id
                        )
                    image_msg = self._image_followup_message(result)
                    if image_msg is not None:
                        messages.append(image_msg)

                # Per-turn aggregate diff.
                from ..tools.diff_utils import summarize_turn_changes

                turn_summary, turn_diff = summarize_turn_changes([r[3] for r in results])
                self.last_turn_diff = turn_diff
                if turn_summary and self.on_thinking:
                    await self.on_thinking(turn_summary)

                # Emit iteration complete log
                if self.on_thinking:
                    await self.on_thinking(f"Iteration {iterations} complete")

                # Adaptive context compaction. The streaming loop (used by local
                # and BYOK models) previously NEVER compacted, so long sessions
                # overflowed the window. Compact here at the turn boundary so the
                # next iteration starts within budget.
                messages = await self._maybe_summarize(messages)

                # Continue loop to get final response after tool execution
                # The next iteration will stream the final response with tool results
                # Important: The model should provide a summary after seeing tool results
            else:
                # No tool calls. If the output was cut at the max-token limit,
                # ask the model to continue from where it stopped; the
                # continuation streams seamlessly after the partial text.
                auto_continue_limit = min(
                    max(0, self.config.max_auto_continues),
                    max(0, self.config.loop_policy.auto_continue_limit),
                )
                if stream_finish_reason == "length" and auto_continues < auto_continue_limit:
                    auto_continues += 1
                    messages.append(AgentMessage(role="assistant", content=full_content))
                    messages.append(
                        AgentMessage(
                            role="user",
                            content=(
                                "Your previous message was cut off at the output-token "
                                "limit. Continue from exactly where it stopped. Do not "
                                "repeat any text you already produced."
                            ),
                        )
                    )
                    if self.on_thinking:
                        await self.on_thinking(
                            f"Output hit the token limit; auto-continuing ({auto_continues}/{auto_continue_limit})..."
                        )
                    continue

                # User steered while the model was finishing: keep going with
                # the queued message(s) instead of ending the run.
                if self.steering_pending():
                    messages.append(AgentMessage(role="assistant", content=full_content))
                    if self._session_manager and full_content.strip():
                        self._session_manager.add_assistant_message(full_content)
                    continue

                # No tool calls - we have the final response
                # If we had tool calls in previous iterations but no content now,
                # the model should still provide a summary
                if not full_content.strip() and not fast_chat:
                    # Thinking models sometimes answer a tool result with only
                    # reasoning or nothing at all. Say so rather than ending
                    # the turn silently (the non-streaming loop does the same).
                    yield _empty_response_notice(self.config.provider, self.config.model)
                if self.config.rubric and rubric_rounds >= max(0, self.config.max_rubric_rounds):
                    rubric_result = {"verdict": "ungraded", "reason": "Rubric round limit reached"}
                if self.on_thinking:
                    await self.on_thinking("Response complete")
                if self._session_manager and full_content.strip():
                    self._session_manager.add_assistant_message(full_content)
                if full_content:
                    # Content was already yielded during streaming
                    pass
                self.last_stream_completed = stream_finish_reason != "length" and bool(
                    full_content.strip()
                )
                return

        # Hit max iterations (unless cancelled)
        if not self._cancelled:
            if self.on_thinking:
                await self.on_thinking(f"Reached maximum iterations ({self.config.max_iterations})")
            yield f"\n\n[Reached maximum iterations ({self.config.max_iterations})]"
            if self.config.tool_contract_version == "silicon-v1":
                yield "\nReview this turn’s changes, use Undo, or continue with another local model."

    def cancel(self):
        """Cancel the current agent operation."""
        background_compaction.cancel(self)
        self._cancelled = True

    def reset_cancellation(self):
        """Reset cancellation flag for a new operation."""
        self._cancelled = False
