# Open Factory Spec execution

SuperQode provides OFS v0.1 validation, planning and an opt-in execution profile.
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

## Execute a factory

The [native-change example](../../examples/ofs/native-change/README.md) includes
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
