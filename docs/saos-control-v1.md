# Quorum and SuperagentOS

This is the client contract for the upcoming SuperagentOS.app v0.2.0 server. The
executable reference is in [the socket fixture](../tests/saos_control.py).
The host and guest keep separate vendor login stores. Open the guest console,
create an empty Agent Space, run `saos setup` and sign in there. Use the vendor's
own login procedure, for example `saos agent run codex -- login`. An offline
machine cannot reach network-dependent vendors. To use NAT, choose an already
online machine and select NAT explicitly. Quorum never changes network mode.

## Run a workflow

```sh
sq quorum preview --goal 'Fix addition' --team codex,grok,antigravity \
  --target superagentos --saos-machine dev --saos-space quorum \
  --saos-verifier-isolation overlay_fork
sq quorum run --goal 'Fix addition' --team codex,grok,antigravity \
  --target superagentos --saos-machine dev --saos-space quorum \
  --saos-verifier-isolation overlay_fork
sq quorum watch RUN_ID --jsonl
sq quorum trace RUN_ID --json
sq quorum workflow apply RUN_ID --candidate CANDIDATE_DIGEST
```

The same target flags work with `sq quorum workflow preview` and `sq quorum workflow run`.
Add these fields to a workflow YAML file alongside its existing stages. Local execution
is the default. Preview with auto-start enabled may power on the selected machine.

```yaml
execution_target: superagentos
superagentos:
  machine: dev
  space: quorum
  network_mode: offline
  verifier_isolation: overlay_fork
  auto_start: false
```

Use `--saos-network nat` or `--saos-auto-start` to override these settings. Select
`ephemeral_vm` for a fresh verifier. Its image must be provisioned for the
selected guest seats independently. When running sealed SuperGauge checks, install
this version of SuperQode in the guest Python 3 environment visible to
`python3 -I -m superqode.quorum.guest_checks`. Configure checks with guest-compatible
commands and dependencies. The private trace includes prompts, code, responses,
test output and guest events. Keep exports private. Deleting a host run leaves
guest spaces, forks and checkpoints in SuperagentOS.

## saos-control/v1

Bind an AF_UNIX SOCK_STREAM socket at
`~/Library/Application Support/SuperagentOS/control.sock`, overridden by
`SAOS_MAC_CONTROL_SOCK`. Use a 0700 parent and 0600 socket owned by the current
UID. Reject links and group or other access. Verify peer UID on the server too.
No listener on TCP, host directory sharing, SSH agent forwarding or host
environment inheritance. Bridge guest execution over VSOCK even when NAT is enabled.

Use UTF-8 NDJSON, one request per connection, LF after **every** object. Handle
fragmented and coalesced reads. Multiple concurrent connections are normal. Echo
the request UUID on each frame. Send zero or more events, then exactly one terminal
frame. Allow a request large enough for base64 of a gzip archive of up to 128 MiB
of project files. The client limits the complete wire response to 128 MiB.

```jsonl
{"protocol":"saos-control/v1","id":"14371150-1da1-44ba-9b74-164af58a1b05","op":"exec","params":{"machine":"dev","space":"quorum","cwd":"/work/quorum","argv":["printf","ok"],"timeout_sec":30,"stream":true}}
{"id":"14371150-1da1-44ba-9b74-164af58a1b05","event":"progress","data":{"phase":"started"}}
{"id":"14371150-1da1-44ba-9b74-164af58a1b05","event":"stdout","data":"b2s="}
{"id":"14371150-1da1-44ba-9b74-164af58a1b05","event":"stderr","data":"Cg=="}
{"id":"14371150-1da1-44ba-9b74-164af58a1b05","ok":true,"result":{"exit_code":0,"duration_ms":12,"timed_out":false}}
```

The first line is the request. A failed operation ends with an error frame instead
of the success frame.

```json
{"id":"14371150-1da1-44ba-9b74-164af58a1b05","ok":false,"error":{"code":"machine_stopped","message":"Start the selected machine."}}
```

Reject unknown protocol versions, invalid arguments and unknown operations.
Each output chunk is independently base64 encoded. Concatenate decoded bytes
per stream before interpreting UTF-8. Progress can be any JSON value. A process
failure returns its nonzero exit code in a successful transport response.
EOF before the terminal response cancels the operation. Stop the guest process
group and clean up an unreturned disposable machine. There is no cancel opcode
or automatic replay. A timed-out command must stop in the guest.

### Operations

Each params and result value is a JSON object. A question mark marks an optional
field. Machine IDs and space names match `[A-Za-z0-9][A-Za-z0-9_.-]{0,62}`.
The machine identifier is the string ID from list. A machine row contains
`id, name, power, network, os_version` as strings and `cpus, memory_gib, disk_gib`
as numbers. Power is `running` or `stopped` and network is `offline` or `nat`.

| op | params | result |
| --- | --- | --- |
| ping | {} | {"protocol":"saos-control/v1","app_version":"0.2.0","os_version":"0.6.1"} |
| list | {} | {"machines":[machine rows]} |
| status | {machine} | Machine row directly |
| start, stop | {machine} | {} after transition. A started machine must accept exec |
| exec | {machine, argv, cwd?, space?, env?, stdin_b64?, timeout_sec?, stream?} | {exit_code, duration_ms, timed_out} |
| push_bundle | {machine, space, bundle_b64, base_ref?} | {} after import |
| pull_diff | {machine, space, base_ref?} | {diff, files_changed, checkpoints, trace_jsonl} |
| ephemeral_create | {network, name?, cpus?, memory_gib?} | {"machine":"new-unique-id"} for a ready disposable guest |
| ephemeral_destroy | {machine} | {} after deleting only that disposable guest |

- Execute argv as a string array. Preserve quoting and newlines. Decode stdin_b64
  as raw bytes and close stdin. timeout_sec is numeric, stream and timed_out are
  booleans, exit_code and duration_ms are integers. Constrain cwd to the selected
  guest space. Management commands without a space run outside the project.
  Only explicit LANG, LC_ALL, TERM and NO_COLOR overrides are accepted by the
  client. Quorum sends no env. Use a clean guest subscription environment without
  API keys, provider redirects or host OAuth material. Do not log credentials.
- bundle_b64 holds a gzip-compressed tar of relative regular files with mode
  0644 or 0755. Create the space if needed. Refuse nonempty destinations, absolute
  paths, traversal, links, devices, duplicates and Git metadata. Extract in
  /work/&lt;space&gt; and retain a protected baseline. base_ref is an opaque host
  revision label. No host Git object database is transferred. A build starts
  from the committed base. Planning alone uses the filtered working snapshot.
  Filtering excludes known credential paths. Review ordinary source files and
  verification commands for embedded credentials before submission.
- Return the **cumulative** Git patch from that baseline as UTF-8 text, including
  adds, deletions, mode changes and untracked candidate files. Preserve the final
  LF. Disable rename detection. files_changed and checkpoints are arrays of
  relative paths and label strings respectively. trace_jsonl is a string of
  newline-delimited JSON objects or the empty string. The host rejects unsafe,
  binary, linked or unreviewable changes. Keep the writer space exclusive.
- Use the specified guest network when creating a disposable machine. Return a
  different ID from the source machine. The client checks power and network,
  imports the frozen candidate, runs verification and requests destruction in
  a finally block, including when checks fail or the workflow is cancelled.

### Guest commands and evidence

Preflight probes `saos ready --agent CLIENT --json` for `{"ready":true}` so a
brand-new space name can be created during `push_bundle`. After importing into a
disposable verifier, the client checks `saos ready --space SPACE --agent CLIENT --json`.
The seat mapping is codex → codex, grok → grok, antigravity → agy, claude → claude
and superqode → superqode. The SuperQode headless seat uses the guest Codex CLI
subscription runtime. Choose distinct vendor seats when independent vendor
accounts are required.

```text
saos checkpoint save SPACE LABEL
saos checkpoint fork SPACE LABEL BRANCH --overlay
saos exec --space BRANCH --track --timeout SEC --inline 65536 -- saos agent run CLIENT -- ARGS...
saos exec --space SPACE --track --timeout SEC --inline 65536 -- saos agent run LEAD -- WRITABLE_ARGS...
saos exec --space BRANCH --track --timeout SEC --inline 65536 -- python3 -I -m superqode.quorum.guest_checks --request-file PATH
saos output RUN --stream stdout --offset OFFSET --limit 65536
saos trace export RUN
saos space unmount BRANCH
saos space delete BRANCH --confirm
```

Each branch is a separate `/work/BRANCH` view of the checkpoint and is unmounted
and deleted once read-only work finishes. Only the builder uses the main space.
Freeze and save after every writer round. On SuperagentOS v0.6.1, `saos exec --track`
captures child output to logs and prints a single JSON receipt object on stdout:
`{"run":"<32-hex>","exit_code":0,"duration_ms":21,"timed_out":false,"files_changed":{"added":[],"removed":[],"modified":[]},"change_count":0,"bytes":{"stdout":12,"stderr":0},"inline_truncated":false,"log_truncated":{"stdout":false,"stderr":false},"stdout":"...","stderr":"..."}`.
When `inline_truncated` is true, the client pages full child streams with
`saos output RUN --stream stdout|stderr --offset OFFSET --limit 65536`.
Trace export writes JSONL objects on stdout. Keep guest credentials out of
receipts, errors and traces. Because `saos exec` closes child stdin, the
verification bridge stages the approved config and seal into a private 0600 file
outside `/work` via `exec` before invoking `guest_checks --request-file PATH`,
which unlinks the request file, verifies the frozen candidate digest and returns
a SuperGauge record and manifest. The host retains evidence, rechecks the
candidate digest and requires an explicit Apply.

### Other transports and discovery

`SAOS_TRANSPORT=saos-mac` opts into a proposed `saos-mac control` stdin/stdout
adapter using the same frames. This avoids silent fallback after a permission
error. With the socket unavailable the desktop RPCs report connected=false,
control_socket_available, guidance and safe machine fields from
`Machines/*/machine.json`. Manifest previews have unknown power and cannot run jobs.

On Linux set `SAOS_TRANSPORT=saos-vm` and optionally set `SAOS_VM_CLI` to a
trusted executable path. On PATH the adapter is detected automatically on Linux
unless a socket override is set. Use `SAOS_MACHINE` for discovery and standalone
sandbox runs. The adapter assumes `up|status|down MACHINE` and
`ssh MACHINE REMOTE_COMMAND` with stdin forwarding. Status must report power
and network as JSON or equivalent words. Unknown network fails closed.
The guest needs Python 3, Git and GNU timeout. SSH commands are shell-quoted.
For disposable verification, the KVM wrapper must create a fresh instance for
each generated verify-* name and discard its disk on down. The four-command
contract has no separate disk removal operation.
