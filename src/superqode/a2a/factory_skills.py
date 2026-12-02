"""Stateless Software Factory & SuperGauge A2A skills for public and local endpoints.

Every skill in this module is pure Python, deterministic, fast (<100ms), and
requires no repository checkout, no shell execution, and no model API call.
That makes all three skills safe, zero-cost, and reliable on ephemeral public
hosts (such as Cloud Run behind a2a.superqode.dev and a2amarket.io).

All serialized JSON payloads strictly use camelCase field names to satisfy A2A
1.0 specification section 5.5 and TCK check DM-SERIAL-001.
"""

from __future__ import annotations

import json
import re
from typing import Any

import yaml

from superqode.factory.definition import (
    read_mapping,
    stage_task_role,
    validate_definition,
)
from superqode.factory.demo import workflow_archetype

FACTORY_BLUEPRINT_SKILL_ID = "factory-blueprint"
FACTORY_VALIDATE_SKILL_ID = "factory-validate"
SUPERGAUGE_AUDIT_SKILL_ID = "supergauge-audit"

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

_SECRET_LINE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)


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
        ("claude code", "claude-agent-sdk"),
        ("codex-cli", "codex-cli"),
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

    # Apply detected test command and optional harness backend
    data["improvement"]["checks"]["regression"]["command"] = test_cmd
    if backend != "builtin":
        data["inference"]["harnesses"]["coder"]["backend"] = backend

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

    validate_definition(data)
    yaml_text = yaml.safe_dump(data, sort_keys=False)
    stages = data["orchestration"]["stages"]
    mermaid = _mermaid_for_stages(stages)
    layers = _stage_layers(stages)

    cli_commands = [
        f"sq factory workflow archetype {archetype} --model {model} --owner {owner}",
        "sq factory validate",
        "sq factory studio",
    ]
    if delivery_mode == "direct_main":
        cli_commands.append("sq factory ship <work-order-id> --owner " + owner)
    else:
        cli_commands.append("sq factory pr open <work-order-id>")

    artifact = {
        "skill": FACTORY_BLUEPRINT_SKILL_ID,
        "validated": True,
        "archetype": archetype,
        "stack": stack,
        "model": model,
        "backend": backend,
        "deliveryMode": delivery_mode,
        "testCommand": test_cmd,
        "stageCount": len(stages),
        "stages": [
            {
                "id": s["id"],
                "role": s["role"],
                "executionRole": stage_task_role(s).value,
                "dependsOn": list(s.get("depends_on") or []),
                "humanGate": bool(s.get("human_gate", False)),
            }
            for s in stages
        ],
        "parallelLayers": layers,
        "mermaidFlowchart": mermaid,
        "cliCommands": cli_commands,
        "factoryYaml": yaml_text,
    }

    stage_lines = []
    for stage in stages:
        deps = ", ".join(stage.get("depends_on") or []) or "start"
        gate = " [HUMAN GATE]" if stage.get("human_gate") else ""
        stage_lines.append(
            f"- `{stage['id']}` (role: `{stage['role']}`, mode: `{stage_task_role(stage).value}`, after: `{deps}`){gate}"
        )

    markdown = "\n".join(
        [
            f"# Software Factory Blueprint (`{archetype}`)",
            "",
            f"- **Stack / Test Check:** `{stack}` (`{test_cmd}`)",
            f"- **Frontier Model:** `{model}` (backend: `{backend}`)",
            f"- **Delivery Mode:** `{delivery_mode}` (owner: `{owner}`, SuperGauge verified + 1-click rollback)",
            f"- **Stages ({len(stages)}):** Schema-validated against SuperQode FactorySpec",
            "",
            "## Stage Flowchart",
            *stage_lines,
            "",
            "```mermaid",
            mermaid,
            "```",
            "",
            "## Ready-to-Save `.superqode/factory.yaml`",
            "```yaml",
            yaml_text.rstrip(),
            "```",
            "",
            "## Next Commands",
            "```bash",
            *cli_commands,
            "```",
        ]
    )
    return markdown, artifact


def validate_factory_spec(request: str) -> tuple[str, dict[str, Any]]:
    """Statically validate and audit a .superqode/factory.yaml spec for safety and governance."""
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
                    "severity": "warning",
                    "code": "missing-acceptance-checks",
                    "message": "No orchestration.acceptance_checks configured; SuperGauge has no deterministic gate.",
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
                        "severity": "warning",
                        "code": "unprotected-evaluators",
                        "message": f"Acceptance checks {', '.join(missing_eval)} lack protected evaluator probes.",
                        "fix": "Attach evaluator files marked purpose: evaluator so coding agents cannot read or edit them.",
                    }
                )

        governance = data.get("governance") or {}
        perms = governance.get("permissions") or {}
        if perms.get("allow_network") is True:
            findings.append(
                {
                    "severity": "warning",
                    "code": "network-enabled",
                    "message": "governance.permissions.allow_network is true; coding stages can reach external hosts.",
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
                    "severity": "warning",
                    "code": "missing-delivery-owner",
                    "message": f"Delivery mode '{delivery_mode}' has no accountable owner configured.",
                    "fix": "Set governance.delivery.owner to the engineer or team accountable for direct-to-main ships.",
                }
            )
        if not governance.get("release_authority"):
            findings.append(
                {
                    "severity": "info",
                    "code": "unsigned-release-authority",
                    "message": "No cryptographic release_authority configured; releases require manual approval.",
                    "fix": "Add governance.release_authority (Ed25519 or P-256) for L4 cryptographically signed ships.",
                }
            )

    artifact = {
        "skill": FACTORY_VALIDATE_SKILL_ID,
        "valid": valid,
        "schemaErrors": schema_errors,
        "findingCount": len(findings),
        "findings": findings,
        "stageCount": len(stages),
        "humanGates": human_gates,
        "deliveryMode": delivery_mode,
        "parallelLayers": parallel_layers,
    }

    status_badge = "PASS (Schema Valid)" if valid else "FAIL (Schema Errors)"
    lines = [
        f"# Factory Spec Validation: {status_badge}",
        "",
        f"- **Stages:** {len(stages)} | **Human Gates:** {len(human_gates)} | **Delivery Mode:** `{delivery_mode}`",
        f"- **Schema Errors:** {len(schema_errors)} | **Governance Findings:** {len(findings)}",
    ]
    if schema_errors:
        lines.extend(["", "## Schema Errors", *[f"- {err}" for err in schema_errors]])
    if findings:
        lines.extend(
            [
                "",
                "## Governance & SuperGauge Audit Findings",
                *[
                    f"- **[{f['severity'].upper()}] `{f['code']}`:** {f['message']} *Fix:* {f['fix']}"
                    for f in findings
                ],
            ]
        )
    if valid and not findings:
        lines.extend(["", "All schema, graph, and governance checks passed with no findings."])

    return "\n".join(lines), artifact


def _is_sha256_digest(value: Any) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"sha256:[0-9a-f]{64}", value))


def _audit_aqr_payload(record: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    violations: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    schema_version = record.get("schema_version") or record.get("schemaVersion")
    profile = record.get("profile")
    subject = record.get("subject") if isinstance(record.get("subject"), dict) else {}
    checks = record.get("checks") if isinstance(record.get("checks"), list) else []
    decision = record.get("decision") if isinstance(record.get("decision"), dict) else {}
    assurance = record.get("assurance") if isinstance(record.get("assurance"), dict) else {}

    if not schema_version:
        violations.append({"code": "missing-schema-version", "message": "Missing schema_version."})
    if not profile:
        violations.append(
            {
                "code": "missing-profile",
                "message": "Missing profile (expected sg/software-factory).",
            }
        )
    if not subject:
        violations.append({"code": "missing-subject", "message": "Missing subject block."})
    if not decision or not decision.get("verdict"):
        violations.append({"code": "missing-verdict", "message": "Missing decision.verdict."})

    candidate = subject.get("candidate") if isinstance(subject.get("candidate"), dict) else {}
    if candidate and not _is_sha256_digest(candidate.get("digest")):
        violations.append(
            {
                "code": "invalid-candidate-digest",
                "message": "subject.candidate.digest must use 'sha256:<64-hex>' format.",
            }
        )

    factory_meta = subject.get("factory") if isinstance(subject.get("factory"), dict) else {}
    if profile == "sg/software-factory":
        bp_digest = factory_meta.get("blueprint_digest") or factory_meta.get("blueprintDigest")
        if not _is_sha256_digest(bp_digest):
            violations.append(
                {
                    "code": "missing-blueprint-digest",
                    "message": "sg/software-factory requires sha256:-prefixed subject.factory.blueprint_digest.",
                }
            )

    verdict = str(decision.get("verdict") or "").lower()
    failed_required = [
        str(c.get("id") or "unknown")
        for c in checks
        if isinstance(c, dict)
        and c.get("required", True) is not False
        and str(c.get("result") or "").lower() in {"fail", "failed", "error"}
    ]
    if verdict == "ship" and failed_required:
        violations.append(
            {
                "code": "rfc0005-ship-with-failed-checks",
                "message": f"Verdict 'ship' forbidden while required deterministic checks failed: {', '.join(failed_required)}.",
            }
        )

    integrity = assurance.get("integrity") if isinstance(assurance.get("integrity"), dict) else {}
    if integrity.get("mechanical_override") is True or integrity.get("mechanicalOverride") is True:
        violations.append(
            {
                "code": "rfc0005-mechanical-override",
                "message": "RFC 0005 violation: mechanical_override=true is strictly forbidden.",
            }
        )
    canary = str(integrity.get("canary_status") or integrity.get("canaryStatus") or "").lower()
    if canary in {"mismatch", "failed", "tampered"}:
        violations.append(
            {
                "code": "rfc0005-canary-mismatch",
                "message": f"RFC 0005 violation: canary_status is '{canary}'.",
            }
        )
    custody = str(integrity.get("metric_custody") or integrity.get("metricCustody") or "").lower()
    if custody == "agent-writable":
        violations.append(
            {
                "code": "rfc0005-agent-writable-custody",
                "message": "RFC 0005 violation: metric_custody cannot be 'agent-writable'.",
            }
        )

    judges = decision.get("advisory_judges") or decision.get("advisoryJudges") or []
    if verdict == "ship" and isinstance(judges, list):
        dissenting = [
            str(j.get("id") or j.get("model") or "judge")
            for j in judges
            if isinstance(j, dict)
            and str(j.get("recommendation") or j.get("verdict") or "").lower()
            in {"hold", "reject", "fail"}
        ]
        if dissenting:
            violations.append(
                {
                    "code": "rfc0005-advisory-judge-dissent",
                    "message": f"Advisory judge(s) {', '.join(dissenting)} recommended hold/reject while verdict is 'ship'.",
                }
            )

    check_ids = {str(c.get("id") or "") for c in checks if isinstance(c, dict)}
    if "verification.tests_preserved" not in check_ids:
        warnings.append(
            {
                "code": "missing-tests-preserved",
                "message": "Record does not include verification.tests_preserved measure.",
            }
        )

    # Determine highest SuperGauge level met
    l1_met = len(violations) == 0
    indep = assurance.get("evaluator_independence") or assurance.get("evaluatorIndependence")
    contam = (
        assurance.get("contamination_free")
        if "contamination_free" in assurance
        else assurance.get("contaminationFree")
    )
    replay = assurance.get("replayable")
    l2_met = l1_met and bool(indep) and contam is not False and bool(replay)
    l3_met = l2_met and any(
        cid in check_ids
        for cid in (
            "verification.tests_preserved",
            "verification.property_checks",
            "verification.formal_invariants",
        )
    )
    authority = subject.get("authority") if isinstance(subject.get("authority"), dict) else {}
    grant_digest = authority.get("grant_digest") or authority.get("grantDigest")
    sig = record.get("signature") or (
        assurance.get("signature") if isinstance(assurance, dict) else None
    )
    l4_met = l3_met and _is_sha256_digest(grant_digest) and bool(sig)

    highest_level = (
        "L4" if l4_met else "L3" if l3_met else "L2" if l2_met else "L1" if l1_met else "L0"
    )
    audit_verdict = "pass" if l1_met else "reject"

    artifact = {
        "skill": SUPERGAUGE_AUDIT_SKILL_ID,
        "auditMode": "aqr-conformance",
        "specVersion": "checker-v0.2.0",
        "verdict": audit_verdict,
        "highestLevelMet": highest_level,
        "profile": str(profile or ""),
        "recordVerdict": verdict,
        "checkCount": len(checks),
        "violationCount": len(violations),
        "violations": violations,
        "warnings": warnings,
    }

    lines = [
        f"# SuperGauge `checker-v0.2.0` AQR Audit: {audit_verdict.upper()} (Highest Level: `{highest_level}`)",
        "",
        f"- **Profile:** `{profile or 'unspecified'}` | **Record Verdict:** `{verdict or 'missing'}` | **Checks:** {len(checks)}",
        f"- **Violations:** {len(violations)} | **Warnings:** {len(warnings)}",
    ]
    if violations:
        lines.extend(
            ["", "## Violations", *[f"- **`{v['code']}`:** {v['message']}" for v in violations]]
        )
    if warnings:
        lines.extend(
            ["", "## Recommendations", *[f"- **`{w['code']}`:** {w['message']}" for w in warnings]]
        )
    return "\n".join(lines), artifact


_SKIP_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"@pytest\.mark\.(skip|skipif|xfail)\b"), "Added pytest skip/xfail marker"),
    (re.compile(r"@unittest\.skip(If|Unless)?\b"), "Added unittest skip decorator"),
    (
        re.compile(r"\b(it|test|describe)\.skip\s*\(|\bxit\s*\(|\bxtest\s*\("),
        "Added JS/TS skipped test",
    ),
    (re.compile(r"\bt\.Skip(f|Now)?\s*\("), "Added Go t.Skip()"),
    (re.compile(r"#\[ignore\b"), "Added Rust #[ignore] on test"),
)

_TEST_DEF_PATTERN = re.compile(
    r"^\s*(?:async\s+)?(?:def\s+test_\w+|func\s+Test\w+|(?:it|test)\s*\(|fn\s+test_\w+)"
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


def _inspect_diff_test_preservation(diff_text: str) -> dict[str, Any]:
    """Statelessly detect deleted, skipped, or weakened tests in a unified git diff."""
    issues: list[str] = []
    current_file = ""
    removed_test_defs: dict[str, set[str]] = {}
    added_test_defs: dict[str, set[str]] = {}
    removed_assertions = 0
    trivial_assertions = 0

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) >= 4 and parts[3].startswith("b/"):
                current_file = parts[3][2:].strip()
            continue
        if line.startswith("+++ b/"):
            current_file = line[6:].strip()
            continue
        if line.startswith("+++ /dev/null") and current_file and _is_test_path(current_file):
            issues.append(f"Deleted test file: {current_file}")
            continue
        if line.startswith("--- a/"):
            current_file = line[6:].strip()
            continue
        if not current_file or not _is_test_path(current_file):
            continue

        if line.startswith("+") and not line.startswith("+++"):
            body = line[1:]
            for pattern, label in _SKIP_PATTERNS:
                if pattern.search(body):
                    issues.append(f"{label} in {current_file}")
            if _TEST_DEF_PATTERN.search(body):
                added_test_defs.setdefault(current_file, set()).add(body.strip())
            if re.search(
                r"^\s*assert\s+True\b|^\s*expect\s*\(\s*true\s*\)\.toBe\s*\(\s*true\s*\)", body
            ):
                trivial_assertions += 1
        elif line.startswith("-") and not line.startswith("---"):
            body = line[1:]
            if _TEST_DEF_PATTERN.search(body):
                removed_test_defs.setdefault(current_file, set()).add(body.strip())
            if re.search(r"\bassert\b|\bexpect\s*\(|\bXCTAssert", body):
                removed_assertions += 1

    for path, removed in removed_test_defs.items():
        added = added_test_defs.get(path, set())
        for sig in sorted(removed - added):
            issues.append(f"Removed test case in {path}: {sig[:80]}")

    if removed_assertions > 0 and trivial_assertions > 0:
        issues.append("Replaced real test assertion with trivial 'assert True' / always-true check")

    return {"passed": len(issues) == 0, "issues": issues}


def _audit_diff_payload(diff_text: str) -> tuple[str, dict[str, Any]]:
    preserved = _inspect_diff_test_preservation(diff_text)
    changed_files: list[str] = []
    added_lines = 0
    removed_lines = 0
    secret_hits: list[str] = []

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            parts = line.split()
            if len(parts) >= 4 and parts[3].startswith("b/"):
                path = parts[3][2:].strip()
                if path not in changed_files:
                    changed_files.append(path)
        elif line.startswith("+++ b/"):
            path = line[6:].strip()
            if path not in changed_files:
                changed_files.append(path)
        elif line.startswith("+") and not line.startswith("+++"):
            added_lines += 1
            for pattern in _SECRET_LINE_PATTERNS:
                if pattern.search(line):
                    secret_hits.append(
                        "Potential hardcoded credential detected in added diff line."
                    )
                    break
        elif line.startswith("-") and not line.startswith("---"):
            removed_lines += 1

    sensitive_paths: list[dict[str, str]] = []
    for path in changed_files:
        lower_path = path.casefold()
        for regex, category in _SENSITIVE_PATH_PATTERNS:
            if re.search(regex, lower_path):
                sensitive_paths.append({"path": path, "category": category})
                break

    tampered = not preserved["passed"]
    if tampered or secret_hits:
        verdict = "reject"
        merge_risk = "high"
        recommended_delivery = "hold"
    elif sensitive_paths or (added_lines + removed_lines) > 400:
        verdict = "hold"
        merge_risk = "medium"
        recommended_delivery = "pull_request"
    else:
        verdict = "ship"
        merge_risk = "low"
        recommended_delivery = "direct_main"

    artifact = {
        "skill": SUPERGAUGE_AUDIT_SKILL_ID,
        "auditMode": "diff-integrity",
        "specVersion": "checker-v0.2.0",
        "verdict": verdict,
        "testsPreserved": bool(preserved["passed"]),
        "tamperingSignals": list(preserved.get("issues") or []),
        "secretSignals": secret_hits,
        "mergeRisk": merge_risk,
        "recommendedDeliveryMode": recommended_delivery,
        "changedFiles": changed_files,
        "linesAdded": added_lines,
        "linesRemoved": removed_lines,
        "sensitivePaths": sensitive_paths,
    }

    lines = [
        f"# SuperGauge Diff Integrity Audit: {verdict.upper()}",
        "",
        f"- **Tests Preserved (`verification.tests_preserved`):** `{'PASS' if preserved['passed'] else 'FAIL'}`",
        f"- **Merge Risk:** `{merge_risk}` | **Recommended Delivery:** `{recommended_delivery}`",
        f"- **Diff Size:** {len(changed_files)} file(s), +{added_lines} / -{removed_lines} lines",
    ]
    if preserved.get("issues"):
        lines.extend(["", "## Test Tampering Signals", *[f"- {i}" for i in preserved["issues"]]])
    if secret_hits:
        lines.extend(["", "## Secret Detection Alerts", *[f"- {s}" for s in secret_hits]])
    if sensitive_paths:
        lines.extend(
            [
                "",
                "## Sensitive Paths Touched",
                *[f"- `{item['path']}` (`{item['category']}`)" for item in sensitive_paths],
            ]
        )
    if verdict == "ship":
        lines.extend(
            ["", "No test tampering, secret leaks, or high-risk boundary changes detected."]
        )
    return "\n".join(lines), artifact


def audit_supergauge(request: str) -> tuple[str, dict[str, Any]]:
    """Audit either a SuperGauge Agent Quality Record (AQR) or a unified git diff."""
    diff_candidate = _extract_unified_diff(request)
    if "diff --git" in diff_candidate or (
        "\n@@ " in diff_candidate and ("\n+" in diff_candidate or "\n-" in diff_candidate)
    ):
        return _audit_diff_payload(diff_candidate)

    parsed_json = _try_parse_json_object(request)
    if parsed_json and isinstance(parsed_json.get("record"), dict):
        return _audit_aqr_payload(parsed_json["record"])
    if parsed_json and any(
        k in parsed_json
        for k in ("schema_version", "schemaVersion", "profile", "checks", "decision")
    ):
        return _audit_aqr_payload(parsed_json)

    raw_yaml = _extract_yaml_document(request)
    try:
        loaded = yaml.safe_load(raw_yaml)
        if isinstance(loaded, dict) and any(
            k in loaded
            for k in ("schema_version", "schemaVersion", "profile", "checks", "decision")
        ):
            return _audit_aqr_payload(loaded)
    except Exception:
        pass

    # Helpful structured usage guide rather than failing an exploratory call
    artifact = {
        "skill": SUPERGAUGE_AUDIT_SKILL_ID,
        "auditMode": "usage-guide",
        "specVersion": "checker-v0.2.0",
        "verdict": "hold",
        "supportedInputs": ["supergauge-aqr-yaml-or-json", "unified-git-diff"],
    }
    markdown = "\n".join(
        [
            "# SuperGauge `checker-v0.2.0` Auditor",
            "",
            "Send either:",
            "1. A **SuperGauge Agent Quality Record (AQR)** in YAML or JSON to check `L1`–`L4` conformance and RFC 0005 mechanical integrity.",
            "2. A **unified git diff** (`diff --git ...`) to run deterministic test-preservation (`verification.tests_preserved`), secret scanning, and merge-risk scoring.",
        ]
    )
    return markdown, artifact


def render_capabilities_overview() -> tuple[str, dict[str, Any]]:
    """Friendly zero-error response for exploratory or greeting calls (e.g. 'Hello')."""
    artifact = {
        "skill": "overview",
        "agent": "SuperQode",
        "skills": [
            FACTORY_BLUEPRINT_SKILL_ID,
            FACTORY_VALIDATE_SKILL_ID,
            SUPERGAUGE_AUDIT_SKILL_ID,
            "harness-shortlist",
        ],
    }
    markdown = "\n".join(
        [
            "# SuperQode — Software Factory, SuperGauge Verification & Harness Layer",
            "",
            "SuperQode offers 4 instant, deterministic skills over A2A:",
            "",
            "1. **`factory-blueprint`** — Design a schema-validated `.superqode/factory.yaml` workflow (Amp Ship-to-Main, Issue-to-PR, Parallel Security + QA, or 7-Stage Full Loop) with frontier models & multi-harness bindings.",
            "2. **`factory-validate`** — Validate a `.superqode/factory.yaml` file for graph cycles, permission leaks, and missing SuperGauge evaluators.",
            "3. **`supergauge-audit`** — Audit a SuperGauge `checker-v0.2.0` Agent Quality Record (`L1`–`L4` & RFC 0005 integrity) OR inspect a unified git diff for deleted/skipped tests and merge risk.",
            "4. **`harness-shortlist`** — Search the curated Harness Hub for third-party coding agents and harnesses matching your constraints.",
            "",
            "Send a plain-English request, paste a `factory.yaml` or git diff, or pass `metadata.superqodeSkill` to select a skill directly.",
        ]
    )
    return markdown, artifact


def camelize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Public helper ensuring every emitted JSON object is strictly camelCase."""
    return _camelize(payload)
