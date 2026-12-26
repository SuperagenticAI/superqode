# Open Factory Spec adoption audit

This assessment records the state on 10 December 2026, before the adapter shipped. See [Open Factory Spec execution](open-factory-spec.md) for current validation, planning and execution support.

SuperQode already implements much of the software-factory architecture described in Warp's announcement. Its current FactorySpec is **not OFS v0.1 compatible**. Adoption needs both a format adapter and additional execution semantics. Existing governance, protected verification, durable WorkOrders, evaluation and improvement provide a substantial foundation.

## Scope and source versions

Inspected SuperQode at `a22cac126d07721220dc12d6d37ab6afda191056`, initially with a clean working tree. Read the factory definition, snapshot, compiler, execution, workflow composition, skills, intake, historical benchmarks, portability, release, protection and related harness code; checked the factory guides and relevant tests.

External sources:

- [Warp announcement, published 10 December 2026](https://www.warp.dev/blog/introducing-the-open-factory-spec-an-open-specification-for-software-factories), and the [OFS landing page](https://www.warp.dev/open-source/open-factory-spec). Both were retrieved directly after the web reader could not open them. The announcement matches the substance of the post supplied in the request.
- [OFS normative specification](https://github.com/warpdotdev/open-factory-spec/blob/a2e08ab586c0c962b19a74cec89781c8bd6f88fa/SPEC.md), pinned to `a2e08ab586c0c962b19a74cec89781c8bd6f88fa`.
- [All nine JSON schemas](https://github.com/warpdotdev/open-factory-spec/tree/a2e08ab586c0c962b19a74cec89781c8bd6f88fa/schemas), including the common definitions, plus the blueprint guide and repository README.
- [Warp factory examples](https://github.com/warpdotdev/warp-factory-examples/tree/bcf817ab410f8e418128fdf4bc7ba1213c4ab6a2), pinned to `bcf817ab410f8e418128fdf4bc7ba1213c4ab6a2`; inspected the human-gate and revision-loop blueprints, multi-harness example, a worker and scorer, README, and validation script.

The OFS repository publishes a specification, schemas and guides; the inspected tree does not publish Warp's factory orchestration runtime. Claims about Warp's operational scale in its announcement are vendor claims, not independently verified by this audit. OFS is an initial Warp-maintained v0.1 proposal, with an aspiration to become an industry standard. The inspected materials do not supply an independent certification process or complete runtime conformance suite.

## What we already did

The announcement's four engineering goals are already reflected in SuperQode:

| Goal | Existing implementation | Assessment |
| --- | --- | --- |
| Version the factory | FactorySpec, immutable resolved snapshots, source digests, Git source review and commits | Substantial implementation, with tests |
| Reproduce it | Pinned application commits and source snapshots, paired replay, portable configuration exports | Strong configuration/replay basis; external state, dependencies and model behavior are not fully reproduced |
| Extend it | Harness bindings, skills, model routing, workflow stages, backend adapters | Substantial extensibility within explicitly supported contracts |
| Improve it | Held-in/held-out evaluation, paired trials, guarded instruction/skill/route/workflow experiments, adoption reviews | Substantial implementation; distinct from OFS's scorer and benchmark file contracts |

Evidence: [definition](https://github.com/SuperagenticAI/superqode/blob/main/src/superqode/factory/definition.py), [snapshot](https://github.com/SuperagenticAI/superqode/blob/main/src/superqode/factory/snapshot.py), [versioning](https://github.com/SuperagenticAI/superqode/blob/main/src/superqode/factory/versioning.py), [portable export](https://github.com/SuperagenticAI/superqode/blob/main/src/superqode/factory/portable.py), [trials](https://github.com/SuperagenticAI/superqode/blob/main/src/superqode/factory/trials.py), [experiments](https://github.com/SuperagenticAI/superqode/blob/main/src/superqode/factory/experiments.py), [improvement](https://github.com/SuperagenticAI/superqode/blob/main/src/superqode/factory/improvement.py).

Local Git history records the versioned customer-operated Factory implementation on 22 November 2026 (`c6618256`), with protected verification, intake and architecture documentation added that day. This establishes that relevant implementation predates this OFS announcement. It does not establish OFS conformance from SuperQode's first day or priority over other implementations.

SuperQode also has controls beyond what OFS v0.1 standardizes: protected behavioral evaluators, exact-candidate verification, SuperGauge release requirements, signed release authorization, explicit budgets, and guarded optimizer adoption. Preserve these as runtime policy and namespaced extensions. OFS adoption does not require weakening them or making an LLM score release authority.

## Component-by-component comparison

“Existing” below means analogous code exists. It does not mean the OFS resource can currently be loaded or executed.

| OFS component | SuperQode evidence | Current alignment and gap |
| --- | --- | --- |
| Factory tree and entry point | `definition.py`, `.superqode/factory.yaml` | Both use versioned repository-owned YAML. SuperQode uses `apiVersion`, `kind`, seven layer objects and its own required fields. OFS requires `schemaVersion: "0.1"`, `name`, `repositories`, `workerDefaults` and a worker tree. Existing files are incompatible. An OFS tree may live in a subdirectory; `.superqode` placement itself is not the incompatibility. |
| Parsing and validation | `definition.py:read_mapping`, `project_path`, `validate_definition` | Duplicate-key rejection, JSON Schema 2020-12 validation, bounded input and symlink checks are already present. Add all OFS resource schemas, Markdown resource parsing, resource discovery, cross-file checks, and `x-` extension preservation. Native strict objects currently reject these new keys. |
| Workers and foreman | HarnessSpec, compiler harness bindings, WorkOrder roles | Models, instructions, roles and backend bindings exist. No OFS `workers/<name>/worker.md` loader, exactly-one-foreman invariant, worker identity registry or OFS `spawnableBy` enforcement was found. A backend agent is not automatically an OFS foreman. |
| Inheritance | `snapshot.py:harness_data`, `harness/loader.py:_deep_merge_dicts` | Harness inheritance exists, but recursively merges maps. OFS has distinct worker/automation and scorer chains, field-specific null behavior, replacement of secret lists and MCP maps, and additive automation repository requirements. A separate resolver is necessary. |
| Blueprint transitions | `contracts.py`, `workflow.py`, `compiler.py` | Typed predecessor outputs and explicit equality branches exist. Native orchestration is a dependency DAG, with a specialized finite implement/review expansion. It does not implement arbitrary ordered natural-language transitions, nested OFS scopes, direct stage entry and scope completion. |
| Worker session semantics | `workorders/runner.py:_execute_harness_task`, `compiler.py` | Task execution initializes a harness for a task; compiled harnesses are named per stage. OFS requires same-worker stages to run inline in that worker's session and different workers to run as children. Stage-by-stage conversion would lose a required semantic distinction. |
| Human gates | `workorders/store.py`, `human_gate` metadata, composition tests | Durable explicit gates with digest binding already exist. Native gates pause before task execution. OFS gates are ordered named pause points during/upon stage completion and expose human answers to transitions. Map timing, identity, answer vocabulary and resume behavior explicitly. |
| Skills | `factory/skills.py`, snapshot context capture | `SKILL.md`, frontmatter, immutable skill sources and explicit binding exist. OFS discovers factory-wide and worker-scoped directories, with local-name precedence. Native factory bindings are opt-in and currently limited to eight selected assets per binding; standard skill discovery/precedence requires an adapter. |
| Automations | `intake.py`, native intake definitions | Signed GitHub/Linear/monitor inputs, scope/action filtering, queue bounds, receipts and deduplication exist. OFS trigger resources, arbitrary provider/event naming, AND filters, worker/stage targeting and per-run overrides are absent as a unified contract. Provider names are runtime-defined, so adopting OFS does not require implementing every integration vendor. |
| Schedules | `intake.py:tick`, `interval_minutes` schema | Existing scheduler queues a job per fixed interval when ticked by an external supervisor. OFS declares cron expressions interpreted in UTC. Interval scheduling is not a general cron implementation. |
| Runners | Native `compute.runner: worktree`; sandbox and operations modules | Local isolated execution and macOS/Linux host operations exist. The Factory schema permits only `worktree`; it does not consume OFS runner OS/architecture/image/shape/setup/capability declarations. General sandbox adapters elsewhere do not establish this Factory integration. |
| Governance and credentials | `governance.py`, compiler permission intersection, `protection.py`, release code | Permission ceilings, budgets, protected checks, runtime credential facilities and signed release exist. OFS secret-name exposure, harness auth, MCP maps, host-level network policy and cloud federation declarations need dedicated mappings and enforcement. No OFS `allowedHosts`/`deniedHosts` policy path was found in the factory boundary. |
| Repositories | Native repository baseline, `data_context.repositories`, `multirepo.py` | Pinned primary repository execution and read-only impacted-repository discovery exist. This is not OFS multi-forge repository preparation, deferred checkout or additive `requiredRepos` execution. |
| Scorers | `harness/evaluators.py`, `factory/verification.py`, gauge subsystem | Rubric evaluation and advisory model judges exist. OFS scorer Markdown resources, label classifications, thresholds, sampling, target scopes and separate scorer defaults need implementation. Protected acceptance and diagnostic scoring should remain distinct. |
| Benchmarks | `benchmarks.py`, `trials.py`, harness evaluation | Historical task replay, exact Git revisions, baseline/candidate comparisons, held-out splits and cost evidence exist. OFS suite/task file layout, named worker variant matrices, target scopes and multi-repository `startingRepoRefs` need an adapter. Native paired suites are not the same format. |
| Portability | `portable.py`, `test_factory_portable.py` | Editable source export and snapshot reproduction across SuperQode roots are implemented. The export explicitly says another platform needs an adapter and execution there is unverified. It is not currently an OFS export. |

Local evidence paths in the table are under `src/superqode/` unless otherwise stated. The normative distinctions come from OFS sections 1 to 5 and the corresponding pinned schemas linked above.

## Compatibility probes and implementation checks

Ran direct offline probes against the downloaded pinned OFS schemas using `Draft202012Validator` and a local reference registry:

| Probe | Observed result |
| --- | --- |
| Minimal OFS factory mapping with version `0.1`, empty repositories and model defaults | Passes the factory JSON schema. This alone is not a valid full tree; the required foreman must also be supplied. |
| Load that OFS mapping with SuperQode `load_factory` | Rejected: `A full FactorySpec requires apiVersion and kind`. |
| Validate `examples/factory/triage-spec-build.yaml` against OFS factory schema | Rejected for all four missing OFS required properties and native unprefixed properties. |
| Worker role `FOREMAN` against OFS worker schema | Rejected. Lowercase `foreman` passes this field-level check. |
| `schemaVersion: v1alpha1` against OFS factory schema | Rejected; `0.1` is required. |

These are concrete compatibility failures, not a subjective similarity score.

Executed nine existing test modules: factory definition, contracts, composition, intake, skills, portable export, versioning, verification and hardening. Result inside the restricted command environment: **180 passed, 4 skipped, 1 failed** in 126.30 seconds. The failed readiness test expected application exit 7 but received OS sandbox exit 71. Rerunning that one test outside the command sandbox **passed** in 2.78 seconds. This supports an environment-related failure; no product change was made to bypass it.

The four skipped cases require explicit native OS boundary/Linux probes. Many executed tests use simulated model execution or verification probes. This audit did not run paid model calls, a live external integration campaign, a complete multi-platform boundary suite, or cross-vendor execution. Passing native tests supports the native features inspected; it does not establish OFS conformance or universal production readiness.

## Upstream inconsistencies to handle

The linked example repository currently targets Warp's older product format:

- [Example factory](https://github.com/warpdotdev/warp-factory-examples/blob/bcf817ab410f8e418128fdf4bc7ba1213c4ab6a2/examples/blueprint-linear/factory.yaml) uses `schemaVersion: v1alpha1`; OFS requires `"0.1"`.
- [Example worker](https://github.com/warpdotdev/warp-factory-examples/blob/bcf817ab410f8e418128fdf4bc7ba1213c4ab6a2/examples/blueprint-linear/workers/foreman/worker.md) uses `workerRole: FOREMAN`; OFS's enum is lowercase.
- [Example scorer](https://github.com/warpdotdev/warp-factory-examples/blob/bcf817ab410f8e418128fdf4bc7ba1213c4ab6a2/examples/sdlc-issue-to-pr/scorers/review-quality/scorer.md) omits `name`; OFS's scorer schema requires it.
- [Multi-harness example](https://github.com/warpdotdev/warp-factory-examples/blob/bcf817ab410f8e418128fdf4bc7ba1213c4ab6a2/examples/multi-harness/factory.yaml) uses an unprefixed `alias` property absent from the strict OFS factory schema.
- [Example validator](https://github.com/warpdotdev/warp-factory-examples/blob/bcf817ab410f8e418128fdf4bc7ba1213c4ab6a2/scripts/validate_factory_files.py) sends file contents to `/api/v1/factory-files/validate` on Warp's server and intentionally has no local fallback. It is not an independent offline OFS conformance tool.

Pin the normative specification and schemas. Keep legacy Warp import conversion separate and explicit; do not silently normalize incompatible versions under an OFS conformance claim. Offer upstream issue reports or patches for these mismatches when external communication is authorized.

Clarify upstream before full conformance claims: the exact definition of platform egress; allowed/denied host conflict behavior; model-to-harness switching in inherited overrides; and how to handle a missing scorer model/default. These affect interoperability and are not fully operationally specified by the inspected prose. Agree runtime behavior and test it rather than inventing compatibility by assumption.

## Documentation assessment

The architecture is documented in [Code Factory concepts](../concepts/code-factory.md), [Building a Code Factory](software-factory.md), and [Factory Commands](../cli-reference/factory-commands.md). These explain the existing product well enough to establish substantial architectural alignment. They do not document OFS support, a conformance boundary, or an import/export path, because those capabilities are absent.

Concrete corrections and additions:

1. Update the CLI guide's paragraph beginning “The initial compiler supports...” around line 394. It says only native `builtin` stages are supported and conditional transitions, loops and automated optimization are unimplemented. Current compiler backend constants, typed branch contracts, bounded revision-loop expansion and improvement modules contradict that blanket wording. Document supported subsets and backend restrictions precisely.
2. Refresh the triage/spec/build starter's model policy. It combines `default_route: no-subscription` with `alibaba-token-plan/qwen4-max`. Model onboarding explicitly marks Alibaba Token Plan ineligible for autonomous Factory runs, and compiler routing can reject the binding. Replace this with an eligible, user-configured execution binding and validate the quickstart end to end. This is a native example usability issue independent of OFS.
3. Explain that FactorySpec, HarnessSpec and WorkOrders are different contracts: definition, worker execution configuration and durable run state. Add an OFS-to-SuperQode mapping with exact limitations.
4. Replace broad portability language with explicit distinctions: configuration export, OFS document validity, supported execution features, and demonstrated execution on another runtime. Current portable export already carries useful qualifications; make those visible in the main guide.
5. Publish a version-pinned compatibility matrix, a runnable OFS quickstart, extension reference, migration guide and evidence from semantic tests. Add the adoption guide to navigation when an implementation exists.
6. Make OS isolation requirements and backend capability checks explicit. A Git worktree alone does not establish sandbox isolation; the Factory protection path has stronger fail-closed behavior than generic sandbox helpers. Document the actual path used by each backend.

## Recommended implementation architecture

Keep native FactorySpec compatibility. Add an OFS front end and a shared normalized execution model:

```text
Native FactorySpec ──────────────┐
                                ├─ normalized definition / run contracts
OFS tree → schema + tree checks ─┘              │
                                              ├─ existing DAG executor where equivalent
                                              └─ OFS scope/session controller
                                                         │
                                   harness adapters + durable WorkOrders
                                                         │
                                   evidence, verification, release policy
```

The OFS controller must retain scopes, worker sessions, child-run lineage, ordered transitions and named human answers. Do not flatten arbitrary OFS graphs into the current DAG and label the result equivalent. Reuse storage, leases, budgets, candidates and evidence rather than creating a competing delivery ledger.

Resolve OFS inheritance before translating to HarnessSpec. Preserve original sources and extension fields alongside normalized data, with source locations for diagnostics. Record OFS version, schema source commit, source digests, normalized plan, runtime adapter versions, application revisions and run lineage. Preserve unknown `x-` extensions on round trips; reject unsupported required execution capabilities before any setup commands or model calls.

Use a documented `x-superqode` namespace for protected acceptance, release authority, budgets and optimizer policy that OFS does not standardize. Distinguish local runtime policy from portable extensions: a factory that relies on a SuperQode-only release rule cannot claim that another runtime enforces it merely because that runtime accepts the YAML. Show any loss of behavior during export and require review before adopting the converted result.

## Adoption sequence and completion criteria

These are proposed work packages, not implemented commands or promised delivery dates.

| Order | Deliverable | Completion evidence |
| --- | --- | --- |
| 1 | Offline OFS v0.1 loader/validator, pinned schemas and MIT notice | All resource schemas, duplicate YAML keys, frontmatter boundaries, resource identity, references, foreman count, graph invariants and extension behavior covered by positive/negative fixtures; no Warp account or network required |
| 2 | Import/export and migration preview | Native and OFS sources preserved; incompatible fields and behavior losses listed; supported round trips pass; existing native factories continue to work |
| 3 | First OFS execution subset | One foreman and supported harness; session-preserving linear flow, durable gates, child worker handoff and provenance; unsupported features refused with specific diagnostics |
| 4 | Full blueprint controller | Ordered natural-language decisions recorded durably; conditional start, loops, nested scopes, same-worker continuation, child workers, stage entry, named gate answers, restart and budget exhaustion verified |
| 5 | Automation and execution environment adapters | UTC cron, provider filters, worker/stage targeting, webhook authentication modes, idempotency, secret/MCP exposure, runner lifecycle, host egress enforcement and repository preparation tested for advertised adapters |
| 6 | Scorer and benchmark interoperability | Label/sampling/target semantics, scorer-default isolation, exact 40-hex repository refs and named model/harness variants; replay retains native protected acceptance and cost evidence |
| 7 | Release evidence and ecosystem contribution | Public versioned support matrix, native and OFS examples, reproducible validation and runtime reports, regression CI; upstream fixture contribution or adoption listing if maintainers accept it |

The fastest useful first release is an offline OFS validator plus a clearly scoped import/export and execution preview. This is a credible early adoption milestone, but cannot be marketed as a complete implementation of OFS v0.1. Blueprint/session behavior and enforceable governance are the larger engineering work; changing the YAML keys alone will not complete adoption.

Required semantic test cases include inheritance with omitted/null/empty values; replacement versus merge; local skill shadowing; missing and multiple foremen; forbidden `spawnableBy` with blueprints; same-session continuity; ordered transitions and gates; nested scope return; loop recovery; unknown stage targets; UTC scheduling; replayed webhook deliveries; OS/image capability mismatch; secret confinement; scorer sampling and independent defaults; and benchmark task/manifest correspondence. Use deterministic fake harnesses for control-flow tests and a small opt-in live smoke suite for each advertised backend.

## Public positioning

Supportable today: “SuperQode already implements repository-owned software factories with durable execution, evaluation, protected verification and governed improvement. We have completed an OFS v0.1 gap assessment.”

After the first implementation milestone: “SuperQode supports offline OFS v0.1 validation and [enumerated import/execution features], against [pinned upstream revision].”

Reserve broader compatibility claims for demonstrated semantic coverage. Do not claim to be the first adopter without independently establishing that fact; aim to be an early independent implementation with public, reproducible evidence.
