# Evidence Format

## Bundle contract

A run bundle is a directory named by a UUIDv4 run ID. It contains `manifest.json`, `manifest.sha256`, `stdout.log`, and `stderr.log`. The manifest is canonical JSON: UTF-8, sorted keys, no insignificant whitespace, and a trailing newline when written to disk.

```text
runs/<run-id>/
├── manifest.json
├── manifest.sha256
├── stdout.log
└── stderr.log
```

## Manifest fields

| Field | Type | Meaning |
|---|---|---|
| `schema_version` | integer | Version of the manifest contract. |
| `run_id` | UUID string | Stable bundle identity. |
| `command` | string array | Exact argv passed to the child process. |
| `working_directory` | string | Absolute directory used for execution. |
| `started_at`, `finished_at` | RFC 3339 strings | UTC execution boundaries. |
| `duration_ms` | integer | Wall-clock duration measured by the recorder. |
| `exit_code` | integer | Child exit status, with 126/127 used for spawn failures. |
| `status` | string | `passed` when exit code is zero, otherwise `failed`. |
| `inputs`, `outputs` | artifact arrays | Explicitly declared content references. |
| `environment` | object | OS, Python version, executable, and redacted variables. |
| `stdout_file`, `stderr_file` | string | Basename references to captured logs. |
| `tool_version` | string | ReproLedger version that wrote the record. |

## Artifact references

A file reference has `path`, `kind: file`, `size_bytes`, and `sha256`. A directory reference has the same fields plus a sorted `children` array. Directory hashes are hashes of the canonical child reference list, not a platform-specific directory inode or timestamp. Paths are relative to the recorded working directory when possible.

## Integrity boundary

`manifest.sha256` contains the SHA-256 digest of the exact bytes of `manifest.json`. Verification first checks this sidecar and then recomputes every declared artifact. The log files are intentionally not included in the manifest digest because they are captured outputs; future schema versions may add log digests without breaking current readers.

## Interchange exports

The OpenLineage exporter maps inputs and outputs to dataset-shaped objects and carries ReproLedger metadata in facets. The in-toto-style exporter maps outputs to subjects and inputs to materials, with a predicate describing the command and byproducts. Both exports are unsigned in version 0.1 and must not be treated as authenticated attestations.
