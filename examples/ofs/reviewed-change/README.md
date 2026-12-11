# OFS reviewed-change example

Validate this example from the SuperQode repository root:

```sh
python -m superqode.ofs validate examples/ofs/reviewed-change
python -m superqode.ofs inspect examples/ofs/reviewed-change --json
```

This is an OFS v0.1 document example, not an executable SuperQode factory.
The model names and container image are illustrative. Validation never pulls
the image, starts a worker, calls a scorer, or opens the human gate. The current
tooling does not register or execute the `x-superqode` example marker.

See [the implementation boundary](../../../docs/advanced/open-factory-spec.md).
