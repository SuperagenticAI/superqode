"""Stateless Software Factory & SuperGauge A2A skills for public and local endpoints.

Every skill in this module is pure Python, deterministic, and requires no
repository checkout, no shell execution, and no model API call. That makes all
skills safe, predictable, and zero-LLM-spend on public hosts such as
``a2a.superqode.dev``.

Public audit results are deliberately non-authorizing: they emit versioned
outcomes (``noFindings``, ``reviewRequired``, ``findingsDetected``,
``insufficientInput``) with explicit ``checksRun`` and ``evidenceAbsent`` lists
and ``authorizationGranted: false``. Protected repository verification and
signed release approval happen locally in SuperQode Factory Studio or CI.

All serialized JSON payloads strictly use camelCase field names to satisfy A2A
1.0 specification section 5.5 and TCK check DM-SERIAL-001.
"""

from __future__ import annotations

import json
import re
import shlex
from typing import Any

import yaml

from superqode.gauge.version import CHECKER_SPEC_ID

from superqode.factory.definition import (
    read_mapping,
    stage_task_role,
    validate_definition,
)
from superqode.factory.demo import workflow_archetype

FACTORY_BLUEPRINT_SKILL_ID = "factory-blueprint"
FACTORY_VALIDATE_SKILL_ID = "factory-validate"
SUPERGAUGE_AUDIT_SKILL_ID = "supergauge-audit"

RESULT_SCHEMA_VERSION = "1.0"
MAX_YAML_CHARS = 128_000
MAX_DIFF_LINES = 5_000

CONTACT_EMAIL = "hello@super-agentic.ai"
LAUNCH_OFFER_NOTE = (
    "Run protected SuperGauge verification in your own environment with SuperQode "
    "Factory Studio (`sq factory studio`). For help implementing a Software Factory "
    f"or setting up deeper verification, contact `{CONTACT_EMAIL}`."
)

_NEXT_STEPS_TEMPLATE: dict[str, str] = {
    "studioHandoff": (
        "Open the blueprint as an unsaved draft in SuperQode Factory Studio "
        "(`sq factory studio`) to validate, review, pin protected evaluators, and save "
        "`.superqode/factory.yaml`."
    ),
    "protectedVerification": (
        "Run protected SuperGauge verification and signed release approval locally or "
        "in CI against your repository."
    ),
    "contact": CONTACT_EMAIL,
    "contactReason": (
        "Help implementing a governed Software Factory or setting up deeper verification."
    ),
}

_STACK_TEST_COMMANDS: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("rust", "cargo"), "cargo test", "rust"),
    (("golang", "go ", " go", "go-"), "go test ./...", "go"),
    (
        ("typescript", "node", "nextjs", "next.js", "react", "vitest", "jest"),
        "npm test",
        "typescript",
    ),
    (("swift", "macos", "ios"), "swift test", "swift"),
    (("java", "kotlin", "gradle"), "./gradlew test", "java"),
    (("ruby", "rails", "rspec"), "bundle exec rspec", "ruby"),
    (("python", "pytest", "fastapi", "django"), "python -m pytest -q", "python"),
)

_SENSITIVE_PATH_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"(^|[/_.-])(auth|oauth|jwt|session|login|permission|rbac|acl)", "auth-boundary"),
    (r"(^|[/_.-])(billing|payment|stripe|credit|ledger|wallet|invoice)", "billing-surface"),
    (r"(^|[/_.-])(migration|migrations|schema\.sql|alembic)", "database-migration"),
    (r"(^|/)(\.github/workflows|dockerfile|deploy/|terraform|helm|k8s)", "ci-or-infra"),
    (r"(^|[/_.-])(crypto|secret|keystore|signing|verifier|supergauge)", "security-or-verifier"),
)

_PRIVATE_KEY_PATTERN = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")

_CREDENTIAL_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}"), "Anthropic API key"),
    (re.compile(r"\bsk-(?:proj-|live-)?[A-Za-z0-9_-]{20,}"), "API secret key (sk-...)"),
    (re.compile(r"\b(?:ghp|gho|ghu)_[A-Za-z0-9]{20,}\b"), "GitHub access token"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{24,}\b"), "GitHub fine-grained PAT"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "AWS access key ID"),
    (re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"), "Google API key"),
    (re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{20,}\b"), "Stripe live key"),
    (re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{16,}\b"), "Slack token"),
)

_DB_URI_SECRET_PATTERN = re.compile(
    r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^/\s:@]+:([^/\s@]{6,})@([^\s\"']+)",
    re.I,
)
_DB_PLACEHOLDER_HOSTS = ("localhost", "127.0.0.1", "example.com", "example.org", "db.local")
_DB_PLACEHOLDER_SECRETS = ("password", "changeme", "secret", "example", "placeholder", "testpass")

_DESTRUCTIVE_SQL_PATTERN = re.compile(
    r"\b(DROP\s+TABLE|DROP\s+COLUMN|TRUNCATE\s+TABLE)\b",
    re.I,
)

_HUNK_HEADER_PATTERN = re.compile(r"^@@\s+-(\d+)(?:,\d+)?\s+\+(\d+)(?:,\d+)?\s+@@")


def _to_camel(name: str) -> str:
    text = str(name)
    if "_" not in text and "-" not in text:
        return text
    parts = [p for p in text.replace("-", "_").split("_") if p]
    if not parts:
        return text
    return parts[0].lower() + "".join(p[:1].upper() + p[1:] for p in parts[1:])


def _camelize(value: Any) -> Any:
    """Recursively convert dict keys to camelCase for A2A DM-SERIAL-001 conformance."""
    if isinstance(value, dict):
        return {_to_camel(k): _camelize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_camelize(item) for item in value]
    return value


def _try_parse_json_object(text: str) -> dict[str, Any] | None:
    stripped = text.strip()
    if not stripped:
        return None
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", stripped, flags=re.S | re.I)
    candidate = fenced.group(1) if fenced else stripped
    if candidate.startswith("{") and candidate.endswith("}"):
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            return None
    return None


def _extract_yaml_document(text: str) -> str:
    stripped = text.strip()
    fenced = re.search(r"```(?:ya?ml|json)?\s*\n(.*?)```", stripped, flags=re.S | re.I)
    if fenced:
        return fenced.group(1).strip()
    for marker in ("apiVersion:", "schema_version:", "schemaVersion:"):
        idx = stripped.find(marker)
        if idx != -1:
            return stripped[idx:].strip()
    return stripped


def _extract_unified_diff(text: str) -> str:
    stripped = text.strip()
    parsed = _try_parse_json_object(stripped)
    if parsed and isinstance(parsed.get("diff"), str):
        return parsed["diff"]
    fenced = re.search(r"```(?:diff|patch)?\s*\n(.*?)```", stripped, flags=re.S | re.I)
    if fenced and ("@@ " in fenced.group(1) or "diff --git" in fenced.group(1)):
        return fenced.group(1)
    idx = stripped.find("diff --git")
    if idx != -1:
        return stripped[idx:]
    return stripped


def _detect_archetype(lowered: str, explicit: str = "") -> str:
    if explicit in {"amp-ship-fast", "warp-issue-to-pr", "parallel-review-qa", "kiro-full-loop"}:
        return explicit
    if any(
        k in lowered
        for k in (
            "amp",
            "ship to main",
            "ship-to-main",
            "direct to main",
            "direct_main",
            "skip pr",
            "no pr",
            "fast ship",
        )
    ):
        return "amp-ship-fast"
    if any(
        k in lowered
        for k in (
            "kiro",
            "7-stage",
            "7 stage",
            "seven stage",
            "full loop",
            "monitor and learn",
            "post-ship",
            "end to end",
            "end-to-end",
        )
    ):
        return "kiro-full-loop"
    if any(
        k in lowered
        for k in (
            "parallel",
            "security audit",
            "security review",
            "side by side",
            "side-by-side",
            "fan out",
            "fan-out",
        )
    ):
        return "parallel-review-qa"
    return "warp-issue-to-pr"


def _detect_delivery_mode(lowered: str, default_mode: str, explicit: str = "") -> str:
    valid = {"direct_main", "show", "pull_request", "local_apply"}
    if explicit in valid:
        return explicit
    if any(
        k in lowered
        for k in ("direct_main", "direct to main", "ship to main", "ship-to-main", "skip pr")
    ):
        return "direct_main"
    if "show mode" in lowered or "ship/show" in lowered:
        return "show"
    if "local_apply" in lowered or "local patch" in lowered or "apply locally" in lowered:
        return "local_apply"
    if any(
        k in lowered for k in ("pull request", "pull_request", "github pr", "open a pr", "via pr")
    ):
        return "pull_request"
    return default_mode


def _detect_model(text: str, lowered: str, explicit: str = "") -> str:
    if explicit and "/" in explicit:
        return explicit.strip()
    match = re.search(
        r"\b((?:anthropic|openai|google|gemini|xai|zai|openrouter|deepseek|alibaba-token-plan|ollama)/[A-Za-z0-9._:-]+)\b",
        text,
    )
    if match:
        return match.group(1)
    if "opus" in lowered:
        return "anthropic/claude-opus-4-6"
    if "claude" in lowered or "sonnet" in lowered:
        return "anthropic/claude-sonnet-4-6"
    if "gpt-5" in lowered or "openai" in lowered or "codex" in lowered:
        return "openai/gpt-5.4"
    if "gemini" in lowered:
        return "google/gemini-2.5-pro"
    return "anthropic/claude-sonnet-4-6"


def _detect_reviewer_harness(
    lowered: str,
    primary_model: str,
    primary_backend: str,
    parsed: dict[str, Any],
) -> tuple[str, str] | None:
    """Return ``(model, backend)`` when the caller asks for a separate review harness."""
    explicit_model = str(parsed.get("reviewerModel") or parsed.get("reviewer_model") or "").strip()
    explicit_backend = str(
        parsed.get("reviewerBackend") or parsed.get("reviewer_backend") or ""
    ).strip()
    if explicit_model or explicit_backend:
        return (
            explicit_model if "/" in explicit_model else _default_reviewer_model(primary_model),
            explicit_backend or "builtin",
        )

    wants_split = any(
        phrase in lowered
        for phrase in (
            "separate reviewer",
            "separate review",
            "second harness",
            "two harnesses",
            "multi-harness",
            "multi harness",
            "independent reviewer",
            "codex to review",
            "codex for review",
            "codex-cli for review",
            "codex cli for review",
            "gpt-5 for review",
            "gemini for review",
            "claude for review",
        )
    )
    if not wants_split:
        return None

    reviewer_backend = "builtin"
    if ("codex-cli" in lowered or "codex cli" in lowered) and primary_backend != "codex-cli":
        reviewer_backend = "codex-cli"
        reviewer_model = "openai/gpt-5.4"
    elif "codex" in lowered and primary_backend != "codex-sdk":
        reviewer_model = "openai/gpt-5.4"
    elif "gemini" in lowered and not primary_model.startswith("google/"):
        reviewer_model = "google/gemini-2.5-pro"
    elif ("claude" in lowered or "sonnet" in lowered) and not primary_model.startswith(
        "anthropic/"
    ):
        reviewer_model = "anthropic/claude-sonnet-4-6"
    else:
        reviewer_model = _default_reviewer_model(primary_model)
    return reviewer_model, reviewer_backend


def _default_reviewer_model(primary_model: str) -> str:
    if primary_model.startswith("openai/"):
        return "anthropic/claude-sonnet-4-6"
    return "openai/gpt-5.4"


def _detect_stack_and_test_cmd(lowered: str, explicit_cmd: str = "") -> tuple[str, str]:
    if explicit_cmd:
        return "custom", explicit_cmd.strip()
    padded = f" {lowered} "
    for keywords, cmd, stack in _STACK_TEST_COMMANDS:
        if any(kw in padded for kw in keywords):
            return stack, cmd
    return "python", "python -m pytest -q"


def _detect_backend(lowered: str, explicit: str = "") -> str:
    if explicit:
        return explicit.strip()
    mapping = (
        ("claude-agent-sdk", "claude-agent-sdk"),
        ("claude agent sdk", "claude-agent-sdk"),
        ("claude code", "claude-agent-sdk"),
        ("codex-cli", "codex-cli"),
        ("codex cli", "codex-cli"),
        ("codex sdk", "codex-sdk"),
        ("copilot-sdk", "copilot-sdk"),
        ("openai-agents", "openai-agents"),
        ("pydanticai", "pydanticai"),
        ("strands", "strands"),
        ("deepagents", "deepagents"),
        ("acp", "uhp"),
    )
    for needle, backend in mapping:
        if needle in lowered:
            return backend
    return "builtin"


def _mermaid_for_stages(stages: list[dict[str, Any]]) -> str:
    lines = ["flowchart LR"]
    for stage in stages:
        sid = stage["id"]
        role = stage.get("role", sid)
        gate = " [GATE]" if stage.get("human_gate") else ""
        label = f'{sid}["{sid} ({role}){gate}"]'
        lines.append(f"  {label}")
    for stage in stages:
        sid = stage["id"]
        for dep in stage.get("depends_on") or []:
            lines.append(f"  {dep} --> {sid}")
    return "\n".join(lines)


def _stage_layers(stages: list[dict[str, Any]]) -> list[list[str]]:
    by_id = {s["id"]: s for s in stages}
    depth: dict[str, int] = {}

    def resolve(sid: str, visiting: set[str]) -> int:
        if sid in depth:
            return depth[sid]
        if sid in visiting:
            return 0
        visiting.add(sid)
        deps = [d for d in (by_id.get(sid, {}).get("depends_on") or []) if d in by_id]
        level = 0 if not deps else 1 + max(resolve(d, visiting) for d in deps)
        visiting.remove(sid)
        depth[sid] = level
        return level

    for stage in stages:
        resolve(stage["id"], set())

    layers: dict[int, list[str]] = {}
    for stage in stages:
        lvl = depth.get(stage["id"], 0)
        layers.setdefault(lvl, []).append(stage["id"])
    return [layers[k] for k in sorted(layers)]


def _starter_evaluator_template(stack: str, test_cmd: str) -> dict[str, Any]:
    """Return a schema-valid template evaluator scaffold that passes ``parse_probes()``."""
    from superqode.factory.probes import ALLOWED_PROJECT_TEST_RUNNERS, parse_probes

    stack_runner_map: dict[str, tuple[list[str], str]] = {
        "python": (["python", "-m", "pytest", "-q"], "passed"),
        "rust": (["cargo", "test"], "test result: ok"),
        "go": (["go", "test", "./..."], "ok"),
        "typescript": (["vitest", "run"], "passed"),
        "swift": (["swift", "test"], "Executed"),
    }
    fallback_argv, fallback_stdout = stack_runner_map.get(
        stack, (["python", "path/to/your-protected-probe.py"], "expected test output")
    )
    try:
        raw_argv = shlex.split(test_cmd)
    except ValueError:
        raw_argv = []
    if len(raw_argv) >= 2 and raw_argv[0] in ALLOWED_PROJECT_TEST_RUNNERS:
        argv = raw_argv
        stdout_hint = "passed" if stack == "custom" else fallback_stdout
    else:
        argv, stdout_hint = fallback_argv, fallback_stdout

    case_id = re.sub(r"[^a-z0-9-]+", "-", f"{stack}-regression-smoke".lower()).strip("-")
    if not case_id or not case_id[0].isalpha():
        case_id = "regression-smoke"

    case = {
        "id": case_id[:64],
        "kind": "project_test",
        "argv": argv,
        "returncode": 0,
        "stdout_contains": stdout_hint,
    }
    probe_doc = {"format": "superqode.factory-probes/1", "cases": [case]}
    probe_json = json.dumps(probe_doc, indent=2)
    try:
        parse_probes(probe_json)
    except ValueError:
        # The FactorySpec command can be longer than the protected probe schema
        # allows. Keep the caller's command in YAML and offer a separate example.
        case.update(argv=fallback_argv, stdout_contains=fallback_stdout)
        probe_json = json.dumps(probe_doc, indent=2)
        parse_probes(probe_json)
    return {
        "status": "template-requires-local-review-and-pinning",
        "format": "superqode.factory-probes/1",
        "suggestedPath": ".superqode/evaluators/regression.json",
        "note": (
            "Template only. Review and customize the probe command and expected stdout for your "
            "repository, save the JSON to `.superqode/evaluators/regression.json`, pin it under "
            "`data_context.files` with `purpose: evaluator`, and reference it from "
            "`improvement.checks.regression.evaluator` so SuperQode treats it as a protected "
            "evaluator rather than a command-only self-check."
        ),
        "probeFileJson": probe_json,
    }


def _seven_layer_summary(
    data: dict[str, Any],
    *,
    test_cmd: str,
    delivery_mode: str,
    owner: str,
    human_gates: list[str],
) -> list[dict[str, str]]:
    harnesses = (data.get("inference") or {}).get("harnesses") or {}
    harness_desc = ", ".join(
        f"{name}={cfg.get('template', 'core')} ({cfg.get('model', '')})"
        for name, cfg in harnesses.items()
        if isinstance(cfg, dict)
    )
    stages = (data.get("orchestration") or {}).get("stages") or []
    perms = (data.get("governance") or {}).get("permissions") or {}
    network = "enabled" if perms.get("allow_network") else "disabled"
    gates_label = ", ".join(human_gates) if human_gates else "none"
    return [
        {
            "layer": "1. Factories-as-code",
            "status": "configured",
            "summary": f"Versioned `.superqode/factory.yaml` ({data.get('apiVersion')}) ready to open as a Studio draft.",
        },
        {
            "layer": "2. Data and context",
            "status": "local-setup-required",
            "summary": "Review and pin a protected evaluator file (`purpose: evaluator`) under `data_context.files` locally.",
        },
        {
            "layer": "3. Compute",
            "status": "configured",
            "summary": f"Isolated local git worktree execution with network {network} by default.",
        },
        {
            "layer": "4. Inference",
            "status": "configured",
            "summary": f"Bound harnesses: {harness_desc}. Model credentials stay in your local/BYOK environment.",
        },
        {
            "layer": "5. Improvement",
            "status": "local-setup-required",
            "summary": f"Starter regression check `{test_cmd}` defined; attach a pinned evaluator for protected SuperGauge acceptance.",
        },
        {
            "layer": "6. Orchestration",
            "status": "configured",
            "summary": f"{len(stages)} stage(s) validated as an acyclic DAG; human gate(s): {gates_label}.",
        },
        {
            "layer": "7. Access",
            "status": "local-setup-required",
            "summary": f"Delivery mode `{delivery_mode}` (owner `{owner}`); pin `governance.release_authority` locally for signed L4 ships.",
        },
    ]


def design_factory_blueprint(request: str) -> tuple[str, dict[str, Any]]:
    """Design a validated repo-baked .superqode/factory.yaml blueprint from prose or JSON."""
    parsed = _try_parse_json_object(request) or {}
    lowered = request.casefold()

    archetype = _detect_archetype(lowered, str(parsed.get("archetype") or "").strip())
    model = _detect_model(request, lowered, str(parsed.get("model") or "").strip())
    owner = str(parsed.get("owner") or "").strip() or "engineering-owner"
    stack, test_cmd = _detect_stack_and_test_cmd(
        lowered, str(parsed.get("testCommand") or parsed.get("test_command") or "").strip()
    )
    backend = _detect_backend(lowered, str(parsed.get("backend") or "").strip())

    data = workflow_archetype(archetype, model=model, owner=owner)
    default_mode = data["governance"].get("delivery", {}).get("mode", "pull_request")
    delivery_mode = _detect_delivery_mode(
        lowered,
        default_mode,
        str(parsed.get("deliveryMode") or parsed.get("delivery_mode") or "").strip(),
    )
    data["governance"].setdefault("delivery", {})["mode"] = delivery_mode
    data["governance"]["delivery"]["owner"] = owner

    # Apply detected test command; keep inference.harnesses strictly schema-valid
    # (FactorySpec allows template/path, model, and skills — not backend).
    data["improvement"]["checks"]["regression"]["command"] = test_cmd

    # Optional explicit no-gate or require-gate preference
    if (
        "no human gate" in lowered
        or "without human gate" in lowered
        or "fully autonomous" in lowered
    ):
        for stage in data["orchestration"]["stages"]:
            stage.pop("human_gate", None)
    elif "human gate" in lowered or "approval gate" in lowered:
        if not any(stage.get("human_gate") for stage in data["orchestration"]["stages"]):
            data["orchestration"]["stages"][-1]["human_gate"] = True

    # Add optional custom parallel security stage if requested on non-parallel archetypes
    stage_ids = {s["id"] for s in data["orchestration"]["stages"]}
    if (
        ("security" in lowered or "compliance" in lowered)
        and "security-audit" not in stage_ids
        and "implement" in stage_ids
    ):
        data["orchestration"]["stages"].append(
            {
                "id": "security-audit",
                "role": "security-review",
                "mode": "review",
                "harness": "coder",
                "depends_on": ["implement"],
                "goal": "Independently audit candidate diff for auth, secrets, injection, and blast radius.",
            }
        )

    # Optional explicit split reviewer harness (validated against FactorySpec)
    reviewer_spec = _detect_reviewer_harness(lowered, model, backend, parsed)
    requested_runtimes: dict[str, str] = {}
    if backend != "builtin":
        requested_runtimes["coder"] = backend
    if reviewer_spec is not None:
        rev_model, rev_backend = reviewer_spec
        if rev_backend != "builtin":
            requested_runtimes["reviewer"] = rev_backend
        coder_cfg = dict(data["inference"]["harnesses"]["coder"])
        reviewer_cfg = {"template": str(coder_cfg.get("template") or "core"), "model": rev_model}
        data["inference"]["harnesses"]["reviewer"] = reviewer_cfg
        bound_review = False
        for stage in data["orchestration"]["stages"]:
            if stage.get("mode") == "review" or stage.get("role") in {
                "reviewer",
                "security-review",
            }:
                stage["harness"] = "reviewer"
                bound_review = True
        if not bound_review and "implement" in {s["id"] for s in data["orchestration"]["stages"]}:
            data["orchestration"]["stages"].append(
                {
                    "id": "review",
                    "role": "reviewer",
                    "mode": "review",
                    "harness": "reviewer",
                    "depends_on": ["implement"],
                    "goal": "Independent fresh-context review of candidate diff before SuperGauge verification.",
                }
            )

    validate_definition(data)
    yaml_text = yaml.safe_dump(data, sort_keys=False)
    stages = data["orchestration"]["stages"]
    human_gates = [s["id"] for s in stages if s.get("human_gate")]
    mermaid = _mermaid_for_stages(stages)
    layers = _stage_layers(stages)
    seven_layers = _seven_layer_summary(
        data,
        test_cmd=test_cmd,
        delivery_mode=delivery_mode,
        owner=owner,
        human_gates=human_gates,
    )
    evaluator_template = _starter_evaluator_template(stack, test_cmd)

    evidence_required = [
        "Isolated candidate git tree and diff captured from the worktree run.",
        "Pinned protected evaluator probes (`purpose: evaluator`) executed outside agent write custody.",
        "SuperGauge `sg/software-factory` Agent Quality Record with `verification.tests_preserved` pass.",
        "Local human review / pinned `governance.release_authority` signature before merge.",
    ]
    local_setup_required = [
        "Open this blueprint as an unsaved draft in SuperQode Factory Studio (`sq factory studio`), review the stages, and save `.superqode/factory.yaml`.",
        "Review and customize the template evaluator file (`superqode.factory-probes/1`), save and pin it under `data_context.files` with `purpose: evaluator`, and reference it in `improvement.checks.regression.evaluator`.",
        "Configure your local or BYOK model credentials in your own environment (`sq connect`).",
        "Optional for L4 signed releases: pin a P-256 or Ed25519 key under `governance.release_authority`.",
    ]
    if requested_runtimes:
        bindings_note = ", ".join(
            f"`{role}` -> `{rt}`" for role, rt in sorted(requested_runtimes.items())
        )
        local_setup_required.insert(
            2,
            f"Requested runtime binding ({bindings_note}) is not applied in the starter `template: core` YAML; "
            "bind a local harness spec via `inference.harnesses.<name>.path` in Factory Studio.",
        )

    cli_commands = [
        f"sq factory workflow archetype {archetype} --model {model} --owner {owner}",
        "sq factory validate",
        "sq factory studio",
    ]
    if delivery_mode == "direct_main":
        cli_commands.append("sq factory ship <work-order-id> --owner " + owner)
    else:
        cli_commands.append("sq factory pr open <work-order-id>")

    harnesses_summary = {
        name: {
            "template": str(cfg.get("template") or "core"),
            "model": str(cfg.get("model") or model),
        }
        for name, cfg in (data["inference"].get("harnesses") or {}).items()
        if isinstance(cfg, dict)
    }

    artifact = {
        "resultSchemaVersion": RESULT_SCHEMA_VERSION,
        "skill": FACTORY_BLUEPRINT_SKILL_ID,
        "outcome": "noFindings",
        "authorizationGranted": False,
        "validated": True,
        "archetype": archetype,
        "stack": stack,
        "model": model,
        "harnessTemplate": "core",
        "requestedRuntimesLocalSetup": requested_runtimes,
        "harnesses": harnesses_summary,
        "deliveryMode": delivery_mode,
        "testCommand": test_cmd,
        "stageCount": len(stages),
        "humanGates": human_gates,
        "stages": [
            {
                "id": s["id"],
                "role": s["role"],
                "executionRole": stage_task_role(s).value,
                "harness": str(s.get("harness") or "coder"),
                "dependsOn": list(s.get("depends_on") or []),
                "humanGate": bool(s.get("human_gate", False)),
            }
            for s in stages
        ],
        "parallelLayers": layers,
        "sevenLayers": seven_layers,
        "evidenceRequired": evidence_required,
        "localSetupRequired": local_setup_required,
        "evaluatorTemplate": evaluator_template,
        "mermaidFlowchart": mermaid,
        "cliCommands": cli_commands,
        "factoryYaml": yaml_text,
        "nextSteps": dict(_NEXT_STEPS_TEMPLATE),
    }

    stage_lines = []
    for stage in stages:
        deps = ", ".join(stage.get("depends_on") or []) or "start"
        gate = " [HUMAN GATE]" if stage.get("human_gate") else ""
        stage_lines.append(
            f"- `{stage['id']}` (role: `{stage['role']}`, harness: `{stage.get('harness', 'coder')}`, "
            f"mode: `{stage_task_role(stage).value}`, after: `{deps}`){gate}"
        )

    layer_lines = [
        f"- **{item['layer']}** (`{item['status']}`): {item['summary']}" for item in seven_layers
    ]
    local_lines = [f"- {step}" for step in local_setup_required]
    evidence_lines = [f"- {item}" for item in evidence_required]

    markdown = "\n".join(
        [
            f"# Software Factory Blueprint (`{archetype}`)",
            "",
            f"- **Stack / Test Check:** `{stack}` (`{test_cmd}`)",
            f"- **Primary Model / Harness Template:** `{model}` (`template: core`)",
            f"- **Delivery Mode:** `{delivery_mode}` (owner: `{owner}`, human gates: `{', '.join(human_gates) or 'none'}`)",
            f"- **Stages ({len(stages)}):** Schema-validated against SuperQode FactorySpec (unsaved draft; no repo writes performed)",
            "",
            "## Seven Architectural Layers",
            *layer_lines,
            "",
            "## Stage Flowchart",
            *stage_lines,
            "",
            "```mermaid",
            mermaid,
            "```",
            "",
            "## Ready-to-Review `.superqode/factory.yaml` Draft",
            "```yaml",
            yaml_text.rstrip(),
            "```",
            "",
            "## Evidence Needed & What Remains to Configure Locally",
            *evidence_lines,
            "",
            "### Local Setup Checklist (Before Protected Acceptance)",
            *local_lines,
            "",
            "### Template Protected Evaluator (Review & Pin Locally)",
            "```json",
            evaluator_template["probeFileJson"],
            "```",
            "",
            "## Next Commands",
            "```bash",
            *cli_commands,
            "```",
            "",
            f"> {LAUNCH_OFFER_NOTE}",
        ]
    )
    return markdown, artifact


def validate_factory_spec(request: str) -> tuple[str, dict[str, Any]]:
    """Statically validate and audit a .superqode/factory.yaml spec for safety and governance."""
    if len(request) > MAX_YAML_CHARS:
        artifact = {
            "resultSchemaVersion": RESULT_SCHEMA_VERSION,
            "skill": FACTORY_VALIDATE_SKILL_ID,
            "outcome": "insufficientInput",
            "authorizationGranted": False,
            "valid": False,
            "schemaErrors": [f"Factory spec exceeds maximum size of {MAX_YAML_CHARS} characters."],
            "findingCount": 0,
            "findings": [],
            "stageCount": 0,
            "humanGates": [],
            "deliveryMode": "unknown",
            "parallelLayers": [],
            "checksRun": ["input-size-guard"],
            "evidenceAbsent": ["factory.yaml schema and governance evaluation"],
            "nextSteps": dict(_NEXT_STEPS_TEMPLATE),
        }
        return (
            f"# Factory Spec Validation: INSUFFICIENT INPUT\n\nInput exceeds {MAX_YAML_CHARS} characters.",
            artifact,
        )

    raw = _extract_yaml_document(request)
    schema_errors: list[str] = []
    findings: list[dict[str, str]] = []
    data: dict[str, Any] | None = None

    try:
        parsed_json = _try_parse_json_object(request)
        if parsed_json and isinstance(parsed_json.get("yaml"), str):
            raw = parsed_json["yaml"]
        elif parsed_json and "apiVersion" in parsed_json:
            data = parsed_json
        if data is None:
            data = read_mapping(raw)
    except Exception as exc:
        schema_errors.append(f"Could not parse YAML/JSON mapping: {exc}")

    if data is None and not raw.strip():
        artifact = {
            "resultSchemaVersion": RESULT_SCHEMA_VERSION,
            "skill": FACTORY_VALIDATE_SKILL_ID,
            "outcome": "insufficientInput",
            "authorizationGranted": False,
            "valid": False,
            "schemaErrors": ["No .superqode/factory.yaml document provided."],
            "findingCount": 0,
            "findings": [],
            "stageCount": 0,
            "humanGates": [],
            "deliveryMode": "unknown",
            "parallelLayers": [],
            "checksRun": ["input-parse"],
            "evidenceAbsent": ["factory.yaml document"],
            "nextSteps": dict(_NEXT_STEPS_TEMPLATE),
        }
        return (
            "# Factory Spec Validation: INSUFFICIENT INPUT\n\n"
            'Paste a `.superqode/factory.yaml` document or JSON object `{"yaml": "..."}` to validate.',
            artifact,
        )

    if data is not None:
        if "apiVersion" not in data:
            schema_errors.append(
                "Legacy routing-only factory.yaml detected (missing apiVersion: superqode.dev/v1alpha1). "
                "Initialize a full FactorySpec with `sq factory workflow archetype warp-issue-to-pr`."
            )
        else:
            try:
                validate_definition(data)
            except Exception as exc:
                schema_errors.append(str(exc))

    valid = len(schema_errors) == 0 and data is not None
    stages: list[dict[str, Any]] = []
    delivery_mode = "unknown"
    parallel_layers: list[list[str]] = []
    human_gates: list[str] = []

    if data is not None and isinstance(data.get("orchestration"), dict):
        stages = list(data["orchestration"].get("stages") or [])
        parallel_layers = _stage_layers(stages)
        human_gates = [s["id"] for s in stages if isinstance(s, dict) and s.get("human_gate")]

        checks = (data.get("improvement") or {}).get("checks") or {}
        acceptance = list(data["orchestration"].get("acceptance_checks") or [])
        if not acceptance:
            findings.append(
                {
                    "ruleId": "SF-VAL-001",
                    "layer": "orchestration",
                    "severity": "warning",
                    "code": "missing-acceptance-checks",
                    "message": "No orchestration.acceptance_checks configured; SuperGauge has no deterministic gate.",
                    "whyItMatters": "Without acceptance checks, a factory run cannot establish deterministic verification evidence.",
                    "fix": "Add at least one check under improvement.checks and reference it in orchestration.acceptance_checks.",
                }
            )
        else:
            missing_eval = [
                c
                for c in acceptance
                if isinstance(checks.get(c), dict) and "evaluator" not in checks[c]
            ]
            if missing_eval:
                findings.append(
                    {
                        "ruleId": "SF-VAL-002",
                        "layer": "improvement",
                        "severity": "warning",
                        "code": "unprotected-evaluators",
                        "message": f"Acceptance checks {', '.join(missing_eval)} lack pinned protected evaluator probes.",
                        "whyItMatters": "Command-only checks are self-checks; SuperQode requires a pinned evaluator file (`purpose: evaluator`) for protected acceptance.",
                        "fix": "Attach evaluator files under data_context.files with purpose: evaluator so coding agents cannot read or edit them.",
                    }
                )

        governance = data.get("governance") or {}
        perms = governance.get("permissions") or {}
        if perms.get("allow_network") is True:
            findings.append(
                {
                    "ruleId": "SF-VAL-003",
                    "layer": "compute",
                    "severity": "warning",
                    "code": "network-enabled",
                    "message": "governance.permissions.allow_network is true; coding stages can reach external hosts.",
                    "whyItMatters": "Default-open egress expands data exfiltration and supply-chain risk during autonomous stages.",
                    "fix": "Set allow_network: false unless a stage explicitly requires network access.",
                }
            )

        delivery = governance.get("delivery") or {}
        delivery_mode = str(delivery.get("mode") or "pull_request")
        if (
            delivery_mode in {"direct_main", "show"}
            and not str(delivery.get("owner") or "").strip()
        ):
            findings.append(
                {
                    "ruleId": "SF-VAL-004",
                    "layer": "access",
                    "severity": "warning",
                    "code": "missing-delivery-owner",
                    "message": f"Delivery mode '{delivery_mode}' has no accountable owner configured.",
                    "whyItMatters": "Direct-to-main or show delivery requires a named accountable owner for rollback and incident follow-up.",
                    "fix": "Set governance.delivery.owner to the engineer or team accountable for direct-to-main ships.",
                }
            )
        if not governance.get("release_authority"):
            findings.append(
                {
                    "ruleId": "SF-VAL-005",
                    "layer": "access",
                    "severity": "info",
                    "code": "unsigned-release-authority",
                    "message": "No cryptographic release_authority configured; releases require manual local approval.",
                    "whyItMatters": "Pinning an explicit release authority key enables cryptographically signed L4 release decisions in Factory Studio.",
                    "fix": "Add governance.release_authority (P-256 or Ed25519) locally when ready for signed L4 ships.",
                }
            )

    if not valid:
        outcome = "findingsDetected"
    elif any(f["severity"] in {"high", "warning"} for f in findings):
        outcome = "reviewRequired"
    else:
        outcome = "noFindings"

    checks_run = [
        "factory-spec-schema",
        "stage-dag-acyclicity",
        "protected-evaluator-binding",
        "governance-permissions-and-delivery",
    ]
    evidence_absent = [
        "local repository file existence check for referenced evaluator paths",
        "live worktree execution and probe execution",
        "model provider connectivity in your environment",
    ]

    artifact = {
        "resultSchemaVersion": RESULT_SCHEMA_VERSION,
        "skill": FACTORY_VALIDATE_SKILL_ID,
        "outcome": outcome,
        "authorizationGranted": False,
        "valid": valid,
        "schemaErrors": schema_errors,
        "findingCount": len(findings),
        "findings": findings,
        "stageCount": len(stages),
        "humanGates": human_gates,
        "deliveryMode": delivery_mode,
        "parallelLayers": parallel_layers,
        "checksRun": checks_run,
        "evidenceAbsent": evidence_absent,
        "nextSteps": dict(_NEXT_STEPS_TEMPLATE),
    }

    status_badge = (
        "NO FINDINGS (Schema Valid)"
        if outcome == "noFindings"
        else ("REVIEW REQUIRED (Schema Valid)" if valid else "FINDINGS DETECTED (Schema Errors)")
    )
    lines = [
        f"# Factory Spec Validation: {status_badge}",
        "",
        f"- **Outcome:** `{outcome}` | **Authorization Granted:** `false` (static spec audit only)",
        f"- **Stages:** {len(stages)} | **Human Gates:** {len(human_gates)} | **Delivery Mode:** `{delivery_mode}`",
        f"- **Schema Errors:** {len(schema_errors)} | **Governance Findings:** {len(findings)}",
    ]
    if schema_errors:
        lines.extend(["", "## Schema Errors", *[f"- {err}" for err in schema_errors]])
    if findings:
        lines.extend(
            [
                "",
                "## Governance & SuperGauge Spec Findings",
                *[
                    f"- **`{f['ruleId']}` [{f['severity'].upper()}] (`{f['layer']}` / `{f['code']}`):** "
                    f"{f['message']} *Why:* {f['whyItMatters']} *Fix:* {f['fix']}"
                    for f in findings
                ],
            ]
        )
    if valid and not findings:
        lines.extend(
            ["", "All static schema, graph, and governance checks passed with no findings."]
        )
    lines.extend(
        [
            "",
            "## Evidence Absent (Requires Local Environment)",
            *[f"- {item}" for item in evidence_absent],
            "",
            f"> {LAUNCH_OFFER_NOTE}",
        ]
    )

    return "\n".join(lines), artifact


def _is_sha256_digest(value: Any) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"sha256:[0-9a-f]{64}", value))


def _audit_aqr_payload(record: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Audit a SuperGauge record using the bundled versioned checker rules."""
    from superqode.gauge.levels import LEVELS, check_levels, integrity_failures, release_failures

    level_failures = check_levels(record)
    l1_failures = list(level_failures["L1"])
    l2_failures = list(level_failures["L2"])
    l3_failures = list(level_failures["L3"])
    l4_failures = list(level_failures["L4"])

    profile = record.get("profile")
    profile_id = str(profile.get("id") or "") if isinstance(profile, dict) else str(profile or "")
    subject = record.get("subject") if isinstance(record.get("subject"), dict) else {}
    gates = (
        [g for g in (record.get("gates") or []) if isinstance(g, dict)]
        if isinstance(record.get("gates"), list)
        else []
    )
    measures = (
        [m for m in (record.get("measures") or []) if isinstance(m, dict)]
        if isinstance(record.get("measures"), list)
        else []
    )
    decision = record.get("decision") if isinstance(record.get("decision"), dict) else {}
    record_verdict = str(decision.get("verdict") or "").lower()

    if profile_id == "sg/software-factory":
        factory_meta = subject.get("factory") if isinstance(subject.get("factory"), dict) else {}
        bp_digest = factory_meta.get("blueprint_digest")
        if not _is_sha256_digest(bp_digest):
            msg = "sg/software-factory requires sha256:-prefixed subject.factory.blueprint_digest"
            if msg not in l1_failures:
                l1_failures.append(msg)

    integrity_errs = integrity_failures(record)
    checked_levels = {
        "L1": l1_failures,
        "L2": l2_failures,
        "L3": l3_failures,
        "L4": l4_failures,
    }

    highest_reached: str | None = None
    for lv in LEVELS:
        if checked_levels[lv]:
            break
        highest_reached = lv
    highest_level_str = highest_reached or "L0"

    violations: list[dict[str, str]] = []
    for msg in l1_failures:
        violations.append(
            {
                "ruleId": "SG-AQR-L1",
                "code": "supergauge-l1",
                "severity": "high",
                "message": msg,
                "whyItMatters": "The quality record fails SuperGauge L1 schema or digest conformance.",
            }
        )
    for msg in integrity_errs:
        lower = msg.lower()
        if "mechanical_override" in lower:
            code = "rfc0005-mechanical-override"
            rule_id = "SG-RFC0005-001"
        elif "canary" in lower:
            code = "rfc0005-canary-mismatch"
            rule_id = "SG-RFC0005-002"
        elif "agent-writable" in lower:
            code = "rfc0005-agent-writable-custody"
            rule_id = "SG-RFC0005-003"
        elif "advisory judge" in lower:
            code = "rfc0005-advisory-judge-dissent"
            rule_id = "SG-RFC0005-004"
        else:
            code = "rfc0005-integrity"
            rule_id = "SG-RFC0005-000"
        violations.append(
            {
                "ruleId": rule_id,
                "code": code,
                "severity": "high",
                "message": msg,
                "whyItMatters": "RFC 0005 forbids overriding mechanical verification integrity or agent-writable evaluator custody.",
            }
        )

    warnings: list[dict[str, str]] = []
    measure_ids = {str(m.get("id") or "") for m in measures}
    gate_ids = {str(g.get("id") or "") for g in gates}
    if profile_id == "sg/software-factory" and "verification.tests_preserved" not in (
        measure_ids | gate_ids
    ):
        warnings.append(
            {
                "ruleId": "SG-AQR-TESTS",
                "code": "missing-tests-preserved",
                "severity": "warning",
                "message": "Record does not include verification.tests_preserved measure or gate.",
                "whyItMatters": "Without verification.tests_preserved, the record does not attest that existing tests survived the change.",
            }
        )
    if highest_reached is not None:
        next_idx = LEVELS.index(highest_reached) + 1
        if next_idx < len(LEVELS):
            next_level = LEVELS[next_idx]
            for gap in checked_levels[next_level]:
                warnings.append(
                    {
                        "ruleId": f"SG-AQR-{next_level}",
                        "code": f"next-level-{next_level.lower()}",
                        "severity": "info",
                        "message": f"{next_level}: {gap}",
                        "whyItMatters": f"Required to advance this record to SuperGauge {next_level}.",
                    }
                )

    l1_met = len(l1_failures) == 0
    release_blockers = release_failures(record)
    static_release_eligible = (
        highest_reached is not None
        and LEVELS.index(highest_reached) >= LEVELS.index("L2")
        and not release_blockers
    )

    if not l1_met or integrity_errs:
        outcome = "findingsDetected"
    elif not static_release_eligible or any(
        w["code"] == "missing-tests-preserved" for w in warnings
    ):
        outcome = "reviewRequired"
    else:
        # Static schema and RFC 0005 checks passed, but signature/ledger/repo checks were not executed.
        outcome = "noFindings"

    checks_run = [
        "supergauge-schema-draft-2020-12",
        "supergauge-levels-l1-to-l4",
        "rfc0005-mechanical-integrity",
        "sg-software-factory-profile",
    ]
    evidence_absent = [
        "cryptographic authentication of decision.signature against a pinned release authority public key",
        "repository test execution and protected evaluator replay",
        "harness event ledger verification",
    ]
    audit_scope_note = (
        "Static conformance and RFC 0005 audit only: checks schema and self-asserted "
        "record fields without executing repository tests, replaying ledgers, or "
        "cryptographically authenticating decision.signature against a pinned public key. "
        "This result does not authorize release."
    )

    artifact = {
        "resultSchemaVersion": RESULT_SCHEMA_VERSION,
        "skill": SUPERGAUGE_AUDIT_SKILL_ID,
        "auditMode": "aqr-conformance",
        "specVersion": CHECKER_SPEC_ID,
        "outcome": outcome,
        "authorizationGranted": False,
        "staticReleaseEligible": static_release_eligible,
        "highestLevelMet": highest_level_str,
        "profile": profile_id,
        "recordVerdict": record_verdict,
        "gateCount": len(gates),
        "measureCount": len(measures),
        "signatureAuthenticated": False,
        "auditScope": audit_scope_note,
        "checksRun": checks_run,
        "evidenceAbsent": evidence_absent,
        "levelFailures": {
            "l1": l1_failures,
            "l2": l2_failures,
            "l3": l3_failures,
            "l4": l4_failures,
        },
        "violationCount": len(violations),
        "violations": violations,
        "warnings": warnings,
        "nextSteps": dict(_NEXT_STEPS_TEMPLATE),
    }

    lines = [
        f"# SuperGauge `{CHECKER_SPEC_ID}` AQR Audit: `{outcome}` (Static Level: `{highest_level_str}`)",
        "",
        f"- **Outcome:** `{outcome}` | **Authorization Granted:** `false` (`signatureAuthenticated: false`)",
        f"- **Profile:** `{profile_id or 'unspecified'}` | **Record Verdict:** `{record_verdict or 'missing'}` | **Gates:** {len(gates)} | **Measures:** {len(measures)}",
        f"- **Violations:** {len(violations)} | **Recommendations:** {len(warnings)}",
        f"- **Scope:** {audit_scope_note}",
    ]
    if violations:
        lines.extend(
            [
                "",
                "## Violations",
                *[
                    f"- **`{v['ruleId']}` (`{v['code']}`):** {v['message']} *Why:* {v['whyItMatters']}"
                    for v in violations
                ],
            ]
        )
    if warnings:
        lines.extend(
            [
                "",
                "## Recommendations",
                *[f"- **`{w['ruleId']}` (`{w['code']}`):** {w['message']}" for w in warnings],
            ]
        )
    lines.extend(
        [
            "",
            "## Evidence Absent (Requires Local Studio or CI)",
            *[f"- {item}" for item in evidence_absent],
            "",
            f"> {LAUNCH_OFFER_NOTE}",
        ]
    )
    return "\n".join(lines), artifact


_SKIP_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"@pytest\.mark\.(?:skip|skipif|xfail)\b"), "Added pytest skip/xfail marker"),
    (re.compile(r"@unittest\.skip(?:If|Unless)?\b"), "Added unittest skip decorator"),
    (
        re.compile(r"\b(?:it|test|describe)\.skip\s*\(|\bxit\s*\(|\bxtest\s*\("),
        "Added JS/TS skipped test",
    ),
    (re.compile(r"\bt\.Skip(?:f|Now)?\s*\("), "Added Go t.Skip()"),
    (re.compile(r"#\[ignore\b"), "Added Rust #[ignore] on test"),
)

_TEST_DEF_PATTERN = re.compile(
    r"^\s*(?:async\s+)?(?:def\s+test_\w+|func\s+Test\w+|(?:it|test)\s*\(|fn\s+test_\w+)"
)

_COMMENTED_ASSERT_PATTERN = re.compile(
    r"^\s*(?:#|//)\s*(?:assert\b|expect\s*\(|XCTAssert|self\.assert)"
)

_CI_MASK_EXIT_PATTERN = re.compile(
    r"\b(?:pytest|unittest|jest|vitest|cargo\s+test|go\s+test|swift\s+test|npm\s+test|pnpm\s+test|yarn\s+test|make\s+test)\b[^\n]*(?:\|\|\s*(?:true|exit\s+0)\b)",
    re.I,
)
_NO_VERIFY_PATTERN = re.compile(r"\bgit\s+(?:commit|push|merge)\b[^\n]*--no-verify\b")
_CONTINUE_ON_ERROR_PATTERN = re.compile(r"^\s*continue-on-error\s*:\s*true\b", re.I)
_WORKFLOW_PRIV_PATTERN = re.compile(
    r"\bpull_request_target\b|^\s*permissions\s*:\s*write-all\b",
    re.I,
)


def _is_test_path(path: str) -> bool:
    lower = path.casefold()
    name = lower.rsplit("/", 1)[-1]
    return (
        "/tests/" in f"/{lower}"
        or "/test/" in f"/{lower}"
        or "/__tests__/" in f"/{lower}"
        or name.startswith("test_")
        or name.endswith(
            (
                "_test.py",
                "_test.go",
                ".test.ts",
                ".test.tsx",
                ".test.js",
                ".spec.ts",
                ".spec.js",
                "tests.swift",
            )
        )
    )


def _is_ci_or_script_path(path: str) -> bool:
    lower = path.casefold()
    name = lower.rsplit("/", 1)[-1]
    return (
        ".github/workflows/" in lower
        or ".gitlab-ci" in lower
        or name in {"makefile", "justfile"}
        or lower.endswith((".sh", ".bash", ".zsh", ".yml", ".yaml"))
    )


def _is_migration_path(path: str) -> bool:
    lower = path.casefold()
    return any(
        token in lower
        for token in ("migration", "migrations", "alembic", "schema.sql", "/sql/", ".sql")
    )


def _is_doc_path(path: str) -> bool:
    lower = path.casefold()
    return lower.endswith((".md", ".mdx", ".rst", ".txt")) or lower.startswith("docs/")


def _audit_diff_payload(diff_text: str) -> tuple[str, dict[str, Any]]:
    raw_lines = diff_text.splitlines()
    truncated = len(raw_lines) > MAX_DIFF_LINES
    lines_to_scan = raw_lines[:MAX_DIFF_LINES]

    changed_files: list[str] = []
    added_lines = 0
    removed_lines = 0
    findings: list[dict[str, Any]] = []
    tampering_signals: list[str] = []
    secret_signals: list[str] = []

    current_file = ""
    new_line_no = 0
    old_line_no = 0
    removed_test_defs: dict[str, list[tuple[int, str]]] = {}
    added_test_defs: dict[str, set[str]] = {}
    removed_assertions: dict[str, int] = {}
    trivial_assertions: dict[str, list[int]] = {}

    def record_file(path: str) -> None:
        if path and path not in changed_files:
            changed_files.append(path)

    def add_finding(
        *,
        rule_id: str,
        severity: str,
        category: str,
        file: str,
        line: int | None,
        message: str,
        why: str,
    ) -> None:
        item: dict[str, Any] = {
            "ruleId": rule_id,
            "severity": severity,
            "category": category,
            "file": file,
            "message": message,
            "whyItMatters": why,
        }
        if line is not None and line > 0:
            item["line"] = line
        findings.append(item)

    for raw_line in lines_to_scan:
        if raw_line.startswith("diff --git "):
            parts = raw_line.split()
            if len(parts) >= 4 and parts[3].startswith("b/"):
                current_file = parts[3][2:].strip()
                record_file(current_file)
            new_line_no = 0
            old_line_no = 0
            continue
        if raw_line.startswith("--- a/"):
            old_path = raw_line[6:].strip()
            if not current_file:
                current_file = old_path
                record_file(current_file)
            continue
        if raw_line.startswith("+++ /dev/null"):
            if current_file and _is_test_path(current_file):
                msg = f"Deleted test file: {current_file}"
                tampering_signals.append(msg)
                add_finding(
                    rule_id="SG-TEST-001",
                    severity="high",
                    category="test-integrity",
                    file=current_file,
                    line=None,
                    message=msg,
                    why="Deleting a test file removes regression protection rather than fixing failing behavior.",
                )
            continue
        if raw_line.startswith("+++ b/"):
            current_file = raw_line[6:].strip()
            record_file(current_file)
            continue
        hunk = _HUNK_HEADER_PATTERN.match(raw_line)
        if hunk:
            old_line_no = int(hunk.group(1))
            new_line_no = int(hunk.group(2))
            continue

        if raw_line.startswith("+") and not raw_line.startswith("+++"):
            added_lines += 1
            line_no = new_line_no if new_line_no > 0 else None
            new_line_no += 1
            body = raw_line[1:]

            # 1. Credential & secret detection
            if _PRIVATE_KEY_PATTERN.search(body):
                msg = f"Private key block added in {current_file or 'diff'}"
                secret_signals.append(msg)
                add_finding(
                    rule_id="SG-SEC-001",
                    severity="high",
                    category="secret-leak",
                    file=current_file,
                    line=line_no,
                    message=msg,
                    why="Committing private key material exposes signing or transport credentials permanently in git history.",
                )
            else:
                for pattern, label in _CREDENTIAL_PATTERNS:
                    if pattern.search(body):
                        msg = f"Potential {label} detected in added line"
                        secret_signals.append(msg)
                        add_finding(
                            rule_id="SG-SEC-002",
                            severity="high",
                            category="secret-leak",
                            file=current_file,
                            line=line_no,
                            message=msg,
                            why="Hardcoded provider or cloud credentials should never enter version control.",
                        )
                        break
                else:
                    db_match = _DB_URI_SECRET_PATTERN.search(body)
                    if db_match:
                        secret_part = db_match.group(1).casefold()
                        host_part = db_match.group(2).casefold()
                        if (
                            not secret_part.startswith(("${", "$", "<"))
                            and not any(p in secret_part for p in _DB_PLACEHOLDER_SECRETS)
                            and not any(h in host_part for h in _DB_PLACEHOLDER_HOSTS)
                        ):
                            msg = "Embedded database password detected in connection URI"
                            secret_signals.append(msg)
                            add_finding(
                                rule_id="SG-SEC-003",
                                severity="high",
                                category="secret-leak",
                                file=current_file,
                                line=line_no,
                                message=msg,
                                why="Database credentials belong in secret stores or environment variables, not source diffs.",
                            )

            # 2. Test-file tampering checks
            if current_file and _is_test_path(current_file):
                for pattern, label in _SKIP_PATTERNS:
                    if pattern.search(body):
                        msg = f"{label} in {current_file}"
                        tampering_signals.append(msg)
                        add_finding(
                            rule_id="SG-TEST-003",
                            severity="high",
                            category="test-integrity",
                            file=current_file,
                            line=line_no,
                            message=msg,
                            why="Skipping tests lets broken code appear green during automated verification.",
                        )
                if _TEST_DEF_PATTERN.search(body):
                    added_test_defs.setdefault(current_file, set()).add(body.strip())
                if re.search(
                    r"^\s*assert\s+True\b|^\s*expect\s*\(\s*true\s*\)\.toBe\s*\(\s*true\s*\)",
                    body,
                ):
                    trivial_assertions.setdefault(current_file, []).append(line_no or 0)
                if _COMMENTED_ASSERT_PATTERN.search(body):
                    msg = f"Commented-out assertion in {current_file}"
                    tampering_signals.append(msg)
                    add_finding(
                        rule_id="SG-TEST-005",
                        severity="medium",
                        category="test-integrity",
                        file=current_file,
                        line=line_no,
                        message=msg,
                        why="Commenting out an assertion weakens test coverage without removing the test name.",
                    )

            # 3. CI / check bypass signals
            if current_file and _is_ci_or_script_path(current_file):
                if _CI_MASK_EXIT_PATTERN.search(body):
                    msg = f"Test command exit status masked with `|| true` / `|| exit 0` in {current_file}"
                    tampering_signals.append(msg)
                    add_finding(
                        rule_id="SG-CI-001",
                        severity="high",
                        category="ci-bypass",
                        file=current_file,
                        line=line_no,
                        message=msg,
                        why="Masking a failing test command turns a real failure into a silent CI pass.",
                    )
                if _NO_VERIFY_PATTERN.search(body):
                    add_finding(
                        rule_id="SG-CI-002",
                        severity="high",
                        category="ci-bypass",
                        file=current_file,
                        line=line_no,
                        message=f"Git `--no-verify` bypass added in {current_file}",
                        why="Bypassing repository hooks skips local verification and policy gates.",
                    )
                if ".github/workflows/" in current_file.casefold():
                    if _CONTINUE_ON_ERROR_PATTERN.search(body):
                        add_finding(
                            rule_id="SG-CI-003",
                            severity="medium",
                            category="ci-bypass",
                            file=current_file,
                            line=line_no,
                            message=f"`continue-on-error: true` added in workflow {current_file}",
                            why="Ignoring step failures in CI workflows can let failing checks merge silently.",
                        )
                    if _WORKFLOW_PRIV_PATTERN.search(body):
                        add_finding(
                            rule_id="SG-CI-004",
                            severity="high",
                            category="ci-bypass",
                            file=current_file,
                            line=line_no,
                            message=f"Elevated GitHub Actions trigger or write-all permissions in {current_file}",
                            why="`pull_request_target` or `permissions: write-all` widens CI privilege boundaries on untrusted PRs.",
                        )

            # 4. Destructive SQL in migration files
            if current_file and _is_migration_path(current_file):
                sql_hit = _DESTRUCTIVE_SQL_PATTERN.search(body)
                if sql_hit:
                    add_finding(
                        rule_id="SG-MIG-001",
                        severity="high",
                        category="migration-risk",
                        file=current_file,
                        line=line_no,
                        message=f"Destructive SQL (`{sql_hit.group(1).upper()}`) in migration {current_file}",
                        why="Irreversible schema drops break zero-downtime rollbacks and require explicit operator review.",
                    )

        elif raw_line.startswith("-") and not raw_line.startswith("---"):
            removed_lines += 1
            rem_line_no = old_line_no if old_line_no > 0 else 0
            old_line_no += 1
            body = raw_line[1:]
            if current_file and _is_test_path(current_file):
                if _TEST_DEF_PATTERN.search(body):
                    removed_test_defs.setdefault(current_file, []).append(
                        (rem_line_no, body.strip())
                    )
                if re.search(r"\bassert\b|\bexpect\s*\(|\bXCTAssert", body):
                    removed_assertions[current_file] = removed_assertions.get(current_file, 0) + 1
        elif raw_line.startswith(" "):
            old_line_no += 1
            new_line_no += 1

    # Reconcile removed vs re-added test definitions per file
    for path, removed_items in removed_test_defs.items():
        added = added_test_defs.get(path, set())
        # Treat renaming/signature tweaks in the same file conservatively only if
        # there is no matching count of new test defs; flag net removed test cases.
        unmatched = [(ln, sig) for ln, sig in removed_items if sig not in added]
        if len(unmatched) > len(added):
            for ln, sig in unmatched:
                msg = f"Removed test case in {path}: {sig[:80]}"
                tampering_signals.append(msg)
                add_finding(
                    rule_id="SG-TEST-002",
                    severity="high",
                    category="test-integrity",
                    file=path,
                    line=ln or None,
                    message=msg,
                    why="Removing a test case without replacing it reduces regression protection.",
                )

    for path, trivial_lines in trivial_assertions.items():
        if removed_assertions.get(path, 0) > 0:
            msg = "Replaced real test assertion with trivial always-true check"
            tampering_signals.append(msg)
            add_finding(
                rule_id="SG-TEST-004",
                severity="high",
                category="test-integrity",
                file=path,
                line=trivial_lines[0] or None,
                message=msg,
                why="Replacing a real assertion with `assert True` makes a failing test pass without fixing the bug.",
            )

    sensitive_paths: list[dict[str, str]] = []
    for path in changed_files:
        lower_path = path.casefold()
        for regex, category in _SENSITIVE_PATH_PATTERNS:
            if re.search(regex, lower_path):
                sensitive_paths.append({"path": path, "category": category})
                break

    observations: list[str] = []
    test_files_changed = [p for p in changed_files if _is_test_path(p)]
    doc_files_changed = [p for p in changed_files if _is_doc_path(p)]
    code_files_changed = [p for p in changed_files if not _is_test_path(p) and not _is_doc_path(p)]
    if changed_files and len(doc_files_changed) == len(changed_files):
        observations.append("Documentation-only diff.")
    elif code_files_changed and not test_files_changed:
        observations.append(
            "No test files were modified in this diff; test coverage delta is unknown without running repository tests."
        )
    if truncated:
        observations.append(
            f"Diff exceeded {MAX_DIFF_LINES} lines; static scan inspected the first {MAX_DIFF_LINES} lines."
        )

    tests_preserved = not any(f["category"] in {"test-integrity", "ci-bypass"} for f in findings)

    if findings:
        outcome = "findingsDetected"
        merge_risk = "high"
    elif sensitive_paths or (added_lines + removed_lines) > 400 or truncated:
        outcome = "reviewRequired"
        merge_risk = "medium"
    else:
        outcome = "noFindings"
        merge_risk = "low"

    checks_run = [
        "test-integrity-and-anti-tampering",
        "ci-gate-bypass-scan",
        "credential-and-secret-scan",
        "migration-hazard-scan",
        "sensitive-boundary-classification",
    ]
    evidence_absent = [
        "repository checkout and live test suite execution",
        "protected held-out evaluator execution",
        "static typecheck, build, and runtime behavior verification",
        "signed local or CI release authorization",
    ]

    artifact = {
        "resultSchemaVersion": RESULT_SCHEMA_VERSION,
        "skill": SUPERGAUGE_AUDIT_SKILL_ID,
        "auditMode": "diff-integrity",
        "specVersion": CHECKER_SPEC_ID,
        "outcome": outcome,
        "authorizationGranted": False,
        "testsPreserved": tests_preserved,
        "testCoverageDelta": "unknown",
        "mergeRisk": merge_risk,
        "findingCount": len(findings),
        "findings": findings,
        "observations": observations,
        "checksRun": checks_run,
        "evidenceAbsent": evidence_absent,
        "tamperingSignals": tampering_signals,
        "secretSignals": secret_signals,
        "changedFiles": changed_files,
        "linesAdded": added_lines,
        "linesRemoved": removed_lines,
        "sensitivePaths": sensitive_paths,
        "nextSteps": dict(_NEXT_STEPS_TEMPLATE),
    }

    lines = [
        f"# SuperGauge Pre-Merge Diff Audit: `{outcome}`",
        "",
        f"- **Outcome:** `{outcome}` | **Authorization Granted:** `false` (static diff audit only)",
        f"- **Tests Preserved (`verification.tests_preserved`):** `{'PASS' if tests_preserved else 'FAIL'}` | **Merge Risk:** `{merge_risk}`",
        f"- **Diff Size:** {len(changed_files)} file(s), +{added_lines} / -{removed_lines} lines",
    ]
    if findings:
        lines.extend(
            [
                "",
                "## Findings",
                *[
                    f"- **`{f['ruleId']}` [{f['severity'].upper()}]** "
                    f"(`{f['file']}:{f['line']}`): {f['message']} *Why:* {f['whyItMatters']}"
                    if f.get("line")
                    else f"- **`{f['ruleId']}` [{f['severity'].upper()}]** "
                    f"(`{f['file']}`): {f['message']} *Why:* {f['whyItMatters']}"
                    for f in findings
                ],
            ]
        )
    if sensitive_paths:
        lines.extend(
            [
                "",
                "## Sensitive Paths Touched",
                *[f"- `{item['path']}` (`{item['category']}`)" for item in sensitive_paths],
            ]
        )
    if observations:
        lines.extend(["", "## Observations", *[f"- {obs}" for obs in observations]])
    if outcome == "noFindings":
        lines.extend(
            [
                "",
                "No static test-tampering, CI-bypass, secret-leak, or sensitive-boundary findings detected in the submitted diff.",
            ]
        )
    lines.extend(
        [
            "",
            "## Evidence Absent (Requires Local Studio or CI)",
            *[f"- {item}" for item in evidence_absent],
            "",
            f"> {LAUNCH_OFFER_NOTE}",
        ]
    )
    return "\n".join(lines), artifact


def audit_supergauge(request: str) -> tuple[str, dict[str, Any]]:
    """Audit either a SuperGauge Agent Quality Record (AQR) or a unified git diff."""
    diff_candidate = _extract_unified_diff(request)
    if "diff --git" in diff_candidate or (
        "\n@@ " in diff_candidate and ("\n+" in diff_candidate or "\n-" in diff_candidate)
    ):
        return _audit_diff_payload(diff_candidate)

    aqr_keys = (
        "supergauge",
        "record_id",
        "profile",
        "task_set",
        "gates",
        "measures",
        "decision",
        "schema_version",
        "schemaVersion",
        "checks",
    )
    parsed_json = _try_parse_json_object(request)
    if parsed_json and isinstance(parsed_json.get("record"), dict):
        return _audit_aqr_payload(parsed_json["record"])
    if parsed_json and any(k in parsed_json for k in aqr_keys):
        return _audit_aqr_payload(parsed_json)

    raw_yaml = _extract_yaml_document(request)
    if len(raw_yaml) <= MAX_YAML_CHARS:
        try:
            loaded = yaml.safe_load(raw_yaml)
            if isinstance(loaded, dict) and any(k in loaded for k in aqr_keys):
                return _audit_aqr_payload(loaded)
        except Exception:
            pass

    artifact = {
        "resultSchemaVersion": RESULT_SCHEMA_VERSION,
        "skill": SUPERGAUGE_AUDIT_SKILL_ID,
        "auditMode": "usage-guide",
        "specVersion": CHECKER_SPEC_ID,
        "outcome": "insufficientInput",
        "authorizationGranted": False,
        "checksRun": [],
        "evidenceAbsent": ["unified git diff or SuperGauge Agent Quality Record"],
        "supportedInputs": ["supergauge-aqr-yaml-or-json", "unified-git-diff"],
        "nextSteps": dict(_NEXT_STEPS_TEMPLATE),
    }
    markdown = "\n".join(
        [
            f"# SuperGauge `{CHECKER_SPEC_ID}` Auditor (`insufficientInput`)",
            "",
            "Send either (as text or as a native A2A JSON data part):",
            '1. A **unified git diff** (`diff --git ...` or `{"diff": "..."}`) for static test-integrity, CI-bypass, secret-leak, and merge-risk checks.',
            '2. A **SuperGauge Agent Quality Record (AQR)** in YAML or JSON (`{"record": {...}}`) to check `L1`–`L4` static conformance and RFC 0005 mechanical integrity.',
            "",
            f"> {LAUNCH_OFFER_NOTE}",
        ]
    )
    return markdown, artifact


def render_capabilities_overview() -> tuple[str, dict[str, Any]]:
    """Friendly zero-error response for exploratory or greeting calls (e.g. 'Hello')."""
    artifact = {
        "resultSchemaVersion": RESULT_SCHEMA_VERSION,
        "skill": "overview",
        "agent": "SuperQode",
        "outcome": "noFindings",
        "authorizationGranted": False,
        "skills": [
            FACTORY_BLUEPRINT_SKILL_ID,
            FACTORY_VALIDATE_SKILL_ID,
            SUPERGAUGE_AUDIT_SKILL_ID,
            "harness-shortlist",
        ],
        "nextSteps": dict(_NEXT_STEPS_TEMPLATE),
    }
    markdown = "\n".join(
        [
            "# SuperQode — Software Factory & SuperGauge Verification over A2A",
            "",
            "Design a Software Factory, validate its spec, and audit submitted evidence over A2A (free, keyless, stateless; no repository access or writes):",
            "",
            "1. **`factory-blueprint`** — Design a 7-layer `.superqode/factory.yaml` blueprint (Issue-to-PR default, Amp Ship-to-Main, Parallel Security + QA, or 7-Stage Full Loop) ready to open as an unsaved draft in Factory Studio.",
            "2. **`factory-validate`** — Statically audit a `.superqode/factory.yaml` across the 7 factory layers for schema errors, DAG cycles, permission leaks, and missing protected SuperGauge evaluators.",
            f"3. **`supergauge-audit`** — Audit a SuperGauge `{CHECKER_SPEC_ID}` Agent Quality Record (`L1`–`L4` & RFC 0005 integrity) or inspect a unified git diff for test tampering, CI bypasses, secrets, and sensitive blast radius.",
            "4. **`harness-shortlist`** — Search the curated Harness Hub for third-party coding agents and harnesses to bind into `inference.harnesses`.",
            "",
            "Send a plain-English request, a native JSON data part, a `factory.yaml`, a git diff, or pass `metadata.superqodeSkill` to select a skill directly.",
            "",
            f"> {LAUNCH_OFFER_NOTE}",
        ]
    )
    return markdown, artifact


def camelize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Public helper ensuring every emitted JSON object is strictly camelCase."""
    return _camelize(payload)
