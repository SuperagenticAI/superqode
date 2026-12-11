# Native OFS execution

This example uses the existing SuperQode builtin harness through isolated OFS
worker processes. Supply a configured `provider/model`. File edits require
`--allow-write`; they happen in an independent clone, never in the source checkout.

Prepare a plan, then use its digest to create a run with the same options:

```sh
python -m superqode.ofs plan examples/ofs/native-change \
  --model PROVIDER/MODEL --allow-write

python -m superqode.ofs start examples/ofs/native-change \
  --model PROVIDER/MODEL --allow-write --digest PLAN_DIGEST \
  --repository /absolute/path/to/clean/application \
  --state /absolute/path/outside/application/ofs-state \
  --task 'Describe the requested change'

python -m superqode.ofs advance RUN_ID --state STATE_DIRECTORY --live
python -m superqode.ofs show RUN_ID --state STATE_DIRECTORY --outputs
python -m superqode.ofs answer RUN_ID --state STATE_DIRECTORY \
  --token GATE_TOKEN --response approved --actor maintainer
python -m superqode.ofs advance RUN_ID --state STATE_DIRECTORY --live
```

The final report identifies the private candidate patch and its digest. It is
unverified and grants no merge or release authority. This adapter exposes file
tools; shell, MCP, cloud runners and host allowlist egress need additional
adapters and cannot be silently enabled by a factory file.
