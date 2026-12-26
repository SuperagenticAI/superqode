# Open Factory Spec execution

SuperQode provides OFS v0.1 and v0.2.0 validation, planning and an opt-in execution
profile. Execution support for 0.2.0 hooks and shared components is described below.
Workers use the existing builtin harness in separate processes with private
sessions and candidate clones. Existing FactorySpec execution, coding engines,
harness implementations, WorkOrders, release controls and native CLI registration
are unchanged. Integration code lives under superqode.ofs.

## Validate and inspect

    python -m superqode.ofs validate examples/ofs/reviewed-change
    python -m superqode.ofs inspect examples/ofs/reviewed-change --json

The directory must contain factory.yaml. Validation exits 0 for a passing tree,
1 for invalid or unreadable input, and 2 for invalid CLI arguments. Reports retain
the source digest and upstream revision. Execution support is unassessed until
planning; validation never calls a model or starts workers.

The nine unmodified schemas are pinned to
[OFS a2e08ab586c0c962b19a74cec89781c8bd6f88fa](https://github.com/warpdotdev/open-factory-spec/tree/a2e08ab586c0c962b19a74cec89781c8bd6f88fa).
Source text, hashes and the MIT notice ship as Python data, so installed wheels
need no network schema resolver or new package-data declarations.

Validation checks resource schemas, duplicate YAML keys, JSON-compatible values,
frontmatter fences, UTF-8, foreman count, resource references, blueprint identity
and graph invariants, spawning rules, repository disambiguation, automation
targets, webhook declarations, scorer rubrics and labels, and benchmark task
correspondence. Inspection shows worker-local skill precedence, session topology,
nested scopes, conditional edges, gate counts and runner platforms. Opaque
extensions remain intact and are not interpreted as instructions.

## Open Factory Spec 0.2.0

SuperQode validates OFS 0.1 and OFS 0.2.0 trees. Validation reads
`schemaVersion` in `factory.yaml` and selects the matching pinned schemas.
OFS 0.1 trees keep their previous results. Any other version is reported as
`version.unsupported`. A 0.1 tree that uses `hooks` or shared component
`extends` is invalid, and the diagnostic says the field requires
`schemaVersion: "0.2.0"`.

The nine unmodified 0.2.0 schemas are pinned to
[OFS b1eb020dfc8de1c475c6bfdc8d2a9b6274370785](https://github.com/warpdotdev/open-factory-spec/tree/b1eb020dfc8de1c475c6bfdc8d2a9b6274370785)
and ship beside the 0.1 schemas as Python data.

JSON reports keep the existing `schema_version` and `upstream_commit` fields,
which now follow the declared version. An unsupported declared version keeps its
value in `schema_version` and reports a null `upstream_commit`. Reports also
include `declared_schema_version`, `supported_schema_versions`, a `warnings`
list, and an inventory of `x-` extensions. Warnings never change the exit code.

### Hooks

OFS 0.2.0 allows ordered `hooks` lists in `factory.yaml`, in
`workerDefaults`, and in worker frontmatter. SuperQode parses these lists and
checks the cross-file rules: a hook `repository` must be attached to the
Factory, a path inside a repository must be relative with `/` separators and no
`..`, and a path without a repository must be absolute. It also resolves the
effective hooks for each worker. A worker uses its own list, or
`workerDefaults.hooks` when it declares none, and the Factory-level list is
appended after it. An empty worker list clears the defaults but cannot remove
Factory-level hooks.

SuperQode does not enforce OFS hook sources yet, and it supports no hook format.
Each declared hook produces a `hooks.unsupported_format` warning, so the
declaration is reported and never dropped silently. Inspection lists the declared
hooks, the effective hook count per worker, and the supported formats, without
printing hook paths. Planning adds the `hooks_enforcement_adapter_required`
blocker whenever a worker has effective hooks in an unsupported format, so a run
cannot start while its hooks would go unenforced. Hook directories are not read
or executed.

### Shared components

OFS 0.2.0 lets workers and blueprints reuse shared components with `extends`,
including the `params`, `staffing`, `workers` and `gateOverrides`
customizations on an imported blueprint. SuperQode has no shared component
source and does not resolve these references. Validation reports each authored
reference, including a shared worker named in `worker` or `staffing`, as
`shared_component.unresolved`. The tree is invalid, and planning refuses it.
A shared component is never omitted silently.

### Extensions and the SuperGauge extension point

Extension keys prefixed with `x-` stay opaque to OFS itself. Validation lists
where each one appears, by file and JSON pointer, without emitting its value.
The `x-supergauge` key carries SuperGauge policy, a verify stage marker, a
merge guard marker or a task-set marker.

SuperQode ships a built-in `x-supergauge` handler, vendored from SuperGauge
at tag `checker-v0.4.0`, commit
`c9778d4299f231b0498217a8311988f446b81dfb`. At that tag,
`conformance/check.py` has sha256
`68bc891ba8d79164f415841f3ae2f46ad0b74c7dc369e02b196a94ad2ef7e07f` and
`conformance/checker-files.sha256` has sha256
`52b827f913735eb88a8832c13a86ec270e42094da70faae6e7d28856a3850ca9`. The
adapter first came from
[SuperGauge pull request #11](https://github.com/SuperagenticAI/supergauge/pull/11).
The vendored files live in `superqode.ofs.supergauge` with the pinned tag,
commit, hashes and the Apache-2.0 license recorded there.

The SuperGauge OFS examples pin `checker-v0.4.0` with commit
`d63d6efe408557d38001dbe35adab6e729ea2afc`, the release commit just before the
tag. The checker files are identical at both commits. Following SuperGauge
`conformance/PINNING.md` section 6, a checker pin matches by sha256, and the
pinned commit is accepted when it is the tag commit or that release commit.
The examples now carry real pins, so the `sg.checker-unpinned` warning no
longer appears for them.

With the built-in handler registered, a declared `x-supergauge` reports the
status `handled`. The handler validates every value against
`schema/x-supergauge.schema.json` and applies SuperGauge's cross-site rules,
such as exactly one root policy, a marked verify stage, allowed locations for
each kind, known profiles and measures, and a human gate for tier T2. SuperGauge
errors make the tree invalid. SuperGauge warnings, such as
`sg.checker-unpinned` for a placeholder checker commit, are reported as
warnings. `Diagnostic` gained an optional `severity` field for
this, which defaults to `error`.

To leave `x-supergauge` opaque, set
`superqode.ofs.extensions.BUILTIN_SUPERGAUGE = False` and unregister the
handler. A declared extension then produces an
`extension.supergauge_unhandled` warning and the status
`declared_unhandled`. A caller can also register its own handler, which the
built-in registration never replaces:

    from superqode.ofs import extensions

    extensions.REGISTRY.register(extensions.SUPERGAUGE_EXTENSION, handler)

A handler receives the loaded tree and the `x-supergauge` sites, each with its
path, pointer and value, and returns `Diagnostic` objects from
`superqode.ofs.validation`. If the handler raises or returns anything else,
validation fails with `extension.supergauge_error`.

### SuperGauge verify stage mapping and merge guard

The verify stage mapping and the merge guard are vendored as an optional
integration. SuperQode does not run them automatically.

The mapping is `superqode.ofs.supergauge.ofs_to_aqr`. It projects an OFS tree
plus a verify stage evidence file into a SuperGauge Agent Quality Record. It
runs nothing. Values derived from the tree, such as digests, the credential
split and the stage graph, are computed, and run outcomes come from the
evidence file. The pinned SuperGauge checker remains the only judge of the
record.

    python -m superqode.ofs.supergauge.ofs_to_aqr FACTORY_DIR EVIDENCE.json > record.aqr.json

The merge guard is `superqode/ofs/supergauge/hooks/supergauge/`, with
`hooks.json` for the `cursor` hook format and `merge_guard.py`. It is meant
to sit at the hook source path in the attached repository. It denies guarded
commands such as `gh pr merge` and `git push` unless the pinned checker
passes on a fresh record for the current candidate, and denies when its
configuration is missing. SuperQode does not execute OFS hook sources, so
planning still reports `hooks_enforcement_adapter_required` for trees that
declare them, and the guard has to run in a hook executor or in CI.

The vendored `_jcs.py` canonicalizer is copied from SuperGauge
`conformance/check.py` at `checker-v0.4.0`. It may later be replaced by the
pinned checker from SuperQode pull request #71.

OFS fixtures for 0.1 and 0.2.0 live under `tests/fixtures/ofs/`. The
SuperGauge example trees, evidence files and expected records live under
`tests/fixtures/supergauge-ofs/`.

## Execute a factory

The [native-change example](https://github.com/SuperagenticAI/superqode/blob/main/examples/ofs/native-change/README.md) includes
scope approval, a child implementation worker and a foreman handoff.

    python -m superqode.ofs plan examples/ofs/native-change \
      --model PROVIDER/MODEL --allow-write

Use the returned plan digest with the same options:

    python -m superqode.ofs start examples/ofs/native-change \
      --model PROVIDER/MODEL --allow-write --digest PLAN_DIGEST \
      --repository /path/to/clean/application --state /separate/ofs-state \
      --task 'Describe the requested change'
    python -m superqode.ofs advance RUN_ID --state /separate/ofs-state --live
    python -m superqode.ofs show RUN_ID --state /separate/ofs-state --outputs
    python -m superqode.ofs answer RUN_ID --state /separate/ofs-state \
      --token GATE_TOKEN --response approved --actor maintainer
    python -m superqode.ofs advance RUN_ID --state /separate/ofs-state --live

Start creates private state and an independent clone of the committed repository;
it does not call a model. Advance with --live authorizes bounded harness effects.
Same-worker stages retain their conversation; different workers use child sessions.
Ordered semantic transitions, loops, nested scopes, direct stage entry and ordered
human gates execute through a durable controller. Decisions must satisfy strict
JSON contracts and cannot invent edges or submit a human answer. Unrelated gate
answers leave the gate open with a new token.

Effect receipts survive restarts. Completed effects are reused. Calls without
completion receipts become uncertain; retry with --effect and --reason explicitly
authorizes a potentially repeated call. Cancel works on idle or paused runs.
Active workers are bounded by timeout; interruption kills their process group,
and orphaned workers terminate when their owner disappears.

The max-effects option bounds harness effects, not individual inference requests:
a file-tool effect may perform up to eight agent iterations. Timeout bounds each
effect. Unknown usage remains separate from known totals. This profile does not
claim a spend ceiling.

File tools are confined to the private candidate. Shell and network tools are
not exposed; inference uses the selected provider. MCP discovery is disabled.
Worker imports exclude the candidate directory; Git operations disable hooks and
filesystem monitoring. Parent environment settings and native default sessions
are not modified. Completion produces an unverified candidate.patch and digest.
This integration provides no merge, apply or release command.

## Scoring, events and benchmarks

Scorers use independent defaults, separate sessions, declared labels and
deterministic sampling, including samplingRate zero. Worker/stage targets are
scored after work; task targets after the root scope. The judge-model option pins
an explicit scorer override. Scores grant no release authority.

Plan with --automation NAME prepares an automation target. Dispatch with the
matching digest admits events through provider/event filters. Filter predicates
combine with AND; triggers combine with OR. Deliveries and payloads are
deduplicated. Admission queues a run without starting workers.

    python -m superqode.ofs dispatch FACTORY_ROOT --automation NAME \
      --state STATE_DIRECTORY --digest PLAN_DIGEST \
      --provider custom --event ready --event-file event.json --delivery EVENT_ID
    python -m superqode.ofs tick FACTORY_ROOT --automation NAME \
      --state STATE_DIRECTORY --digest PLAN_DIGEST

Supply the same model, judge-model and write-profile options used during planning.
Webhook events require --webhook NAME and the declared secretName environment
binding. The headers-file option supplies incoming headers; url supplies the
incoming URL. Bearer token, URL-token and GitHub HMAC-SHA256 authentication are
supported; other signature schemes are rejected. Authentication headers do not
become task context. Custom provider events are trusted local caller inputs.
No public listener or integration installation is performed.

Tick supports five-field UTC cron with lists, ranges, steps, named months and
weekdays, standard descriptors and bounded @every durations. Day-of-month and
day-of-week use OR when both are restricted. Every-duration slots align to the
Unix epoch. Repeated ticks queue once per slot. There is no catch-up or background
daemon; invoke ticks through your own supervisor.

The bench-plan, bench-start, bench-advance --live and bench-show commands replay
suite task/configuration matrices. Each task binds one exact local Git commit;
variants get independent clones. An explicit judge model evaluates successCriteria.
Reports retain classifications, usage, pending gates and pinned revisions.
Benchmark results grant no promotion authority.

## Supported runtime boundary

The current execution adapter supports the native builtin harness, one explicitly
bound local repository, file tools, and model-only control/scoring turns. A model
must be specified as provider/model. Existing provider credentials are forwarded
to the worker environment; declaring worker secret exposure is a separate,
unsupported capability.

The planner blocks unsupported harness types, worker secret exposure, MCP servers,
cloud identity federation, container provisioning, runner setup commands, compute
shapes, computer use, host allowlist/denylist egress and multiple repositories.
Explicit host runners must match host OS and architecture. General dynamic
spawning without a blueprint and additional webhook signature schemes need
adapters. No declaration is silently converted into unrestricted execution.
A supported plan shape does not verify model credentials, endpoint availability
or model quality.

Protected verification and signed release remain in the existing native factory
path. OFS output is a draft candidate; it has not passed that path. There is no
automatic conversion that could weaken acceptance or grant release authority.

## Input and state safety

Validation and planning do not import native coding engines. Reads require a
POSIX host with no-follow directory operations. Resource symlinks and escaping
prompt paths are rejected. Limits are 256,000 bytes per file, 4,000,000 captured
bytes, 2,048 entries, 32 path/structure levels, 20,000 YAML structure visits and
100 diagnostics. These are local tooling limits, not OFS-wide restrictions.

Source digests identify captured bytes; reading a changing directory is not an
atomic repository snapshot. Execution pins the resolved plan and a committed
application revision. Native runs use private state outside the source repository,
SQLite effect receipts and exclusive operation locking. No runtime state is
written into the ordinary coding-agent session directory.

Validation does not prove the absence of secrets in arbitrary strings or
extensions, nor full Agent Skills conformance. Default inspection omits prompt
bodies, rubrics, secret bindings, MCP values and extension payloads. Explicit
runtime output inspection exposes run results locally.

See the [original adoption audit](open-factory-spec-audit.md) for the research
baseline. The implementation is an executable OFS profile with explicit capability
boundaries, not a claim of universal OFS conformance.
