# `sq verify`

Standalone SuperGauge verification for a real application: API, Pact or OpenAPI contracts, browser, mobile, and accessibility checks. This command does not start a Quorum review.

Create `.superqode/verify.yaml` with `sq quorum init`. The check definitions and the seal live in [Quorum and real-app verification](../advanced/quorum-verification.md).

```bash
sq verify
sq verify --config .superqode/verify.yaml --out .superqode/verify-out --open
```

| Option | Default | Purpose |
| --- | --- | --- |
| `--config` | `.superqode/verify.yaml` | Verification YAML |
| `--out` | the run directory | Directory for the record and reports |
| `--open` | off | Open the HTML report in a browser |

The command exits with an error when the config file is missing.
