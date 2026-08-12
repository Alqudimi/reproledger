# Configuration and CLI Reference

ReproLedger is intentionally configured through explicit command-line flags in the MVP. There is no implicit network configuration and no required environment variable.

## Ledger location

Every command accepts the global `--ledger` option before the subcommand. If omitted, the ledger is `.reproledger` in the current working directory.

```bash
reproledger --ledger /var/tmp/project-evidence init
reproledger --ledger /var/tmp/project-evidence list --limit 50
```

The ledger contains a SQLite index and a `runs/` directory. The index can be regenerated in a future release from manifests; evidence bundles are the durable source of truth.

## Record a command

```text
reproledger [--ledger PATH] run [--cwd PATH] [--input PATH]... [--output PATH]... -- COMMAND [ARG]...
```

Inputs are hashed before the child process starts. Outputs are hashed after it exits. A path is interpreted relative to `--cwd` unless it is absolute. If an output is missing, the run is not committed because the declaration could not be satisfied.

Commands are passed as an argument vector and are never evaluated by a shell. Use a command such as `sh -c` only when you explicitly want the child process itself to invoke a shell.

## Inspect and verify

`inspect RUN_ID` prints the canonical manifest. `verify RUN_ID` checks the manifest sidecar and every declared input and output. Verification exit codes are:

| Code | Meaning |
|---:|---|
| 0 | Evidence is intact. |
| 3 | User input or stored data is invalid. |
| 4 | Integrity verification failed. |
| 5 | Ledger storage could not be read or written. |
| 10 | Unexpected internal failure. |

## Export

`export RUN_ID --format openlineage` emits a portable lineage event. `export RUN_ID --format intoto` emits a statement-shaped JSON object with an explicit `unsigned: true` marker. These exports are interoperability artifacts; they do not add signer identity or trust.

## Environment redaction

ReproLedger captures a bounded environment snapshot. Names containing `TOKEN`, `SECRET`, `PASSWORD`, `API_KEY`, `PRIVATE_KEY`, `CREDENTIAL`, or `AUTH` are redacted. Values that look like PEM private keys are also redacted. This list is deliberately conservative and cannot replace a review of the evidence before sharing.

## Compatibility

The manifest contains `schema_version`. Additive fields are expected to be backward compatible. Consumers should ignore unknown fields and reject a schema version they cannot interpret rather than silently guessing.
