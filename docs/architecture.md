# ReproLedger Architecture

## Product vision

ReproLedger is a local-first evidence ledger for reproducible software, data, and AI runs. It turns an ordinary command such as `python train.py` or `npm test` into a portable evidence bundle containing the exact command, input and output digests, execution metadata, environment facts, and captured logs. The result is not a claim that a run is reproducible; it is a verifiable record that makes the claim testable.

The product deliberately sits below orchestration and below centralized experiment tracking. It does not attempt to replace MLflow, DVC, lakeFS, Dagster, or OpenLineage. Instead, it provides a small evidence boundary that works for local scripts, CI jobs, and data experiments without requiring a server, a database service, or a cloud account.

## Problem statement

A developer can often say that an experiment, build, or data transformation passed, but cannot quickly answer four operational questions: which command ran, which files were consumed, which artifacts were produced, and whether another machine can verify the same evidence. Existing platforms are powerful but frequently require a tracking server, a data remote, a project-specific integration, or a larger operational surface than a single developer or small repository needs.

ReproLedger addresses this gap by producing a deterministic, content-addressed run record and by separating three concepts that are often conflated:

| Concept | ReproLedger meaning |
|---|---|
| Evidence | What was observed and hashed during one execution. |
| Replay | Whether the recorded command can be invoked again under an explicit policy. |
| Reproducibility | Whether the replay produced the same declared outputs; this is measured, never assumed. |

## Target users

The first users are ML and data practitioners who run local experiments, maintain small pipelines, or need to attach evidence to a pull request. The second group is backend and platform engineers who want a lightweight audit trail for build, migration, benchmark, and verification commands. The third group is open-source maintainers who want portable CI artifacts without introducing a hosted tracking system.

## Core use cases

1. **Record a run.** Execute a command, capture stdout and stderr, hash declared inputs and outputs, and write a manifest to a local ledger.
2. **Inspect evidence.** Read a concise human report or machine-readable JSON manifest without opening a database manually.
3. **Verify integrity.** Recompute hashes and detect modifications to the manifest, logs, or declared artifacts.
4. **Replay safely.** Print or execute the recorded command only after an explicit user action and a policy check.
5. **Compare runs.** Compare commands, environments, input digests, output digests, and exit status across two run IDs.
6. **Export standards-compatible data.** Emit an OpenLineage event and an in-toto-style statement as portable JSON, while clearly marking the evidence as unsigned unless a future signer is configured.

## User stories

| User story | Acceptance signal |
|---|---|
| As a data scientist, I can record a training command and its dataset hashes. | `reproledger run -- python train.py` creates a run with input/output digests. |
| As a maintainer, I can verify a CI evidence bundle offline. | `reproledger verify RUN_ID` reports pass/fail and names the first mismatch. |
| As a reviewer, I can compare two experiments without a web dashboard. | `reproledger diff RUN_A RUN_B` produces a stable, readable diff. |
| As a security-conscious user, I can avoid leaking credentials. | Secret-looking environment variables are redacted by default. |
| As an integrator, I can consume a stable JSON format. | `manifest.json` and exporter schemas are documented and versioned. |

## Functional requirements

- A run must have a unique identifier, start/end timestamps, command argv, working directory, exit code, duration, and tool version.
- Inputs and outputs must be declared explicitly, rather than inferred from arbitrary filesystem activity.
- File and directory digests must be deterministic and bounded by an explicit policy.
- Logs must be captured without hiding the child process exit status.
- Manifests must be written atomically so an interrupted write cannot leave a valid-looking partial record.
- Verification must distinguish missing paths, changed content, changed metadata, and malformed manifests.
- Replay must be opt-in and must not execute a command during inspection or verification.
- Exporters must not silently claim cryptographic authenticity.

## Non-functional requirements

- **Local-first:** the MVP has no service dependency and uses a single ledger directory.
- **Portable:** a ledger can be copied to another machine and inspected with the CLI.
- **Deterministic:** canonical JSON and stable hashing make the same logical record comparable.
- **Secure by default:** no shell interpolation, no implicit recursive capture, and environment redaction.
- **Testable:** core domain logic is pure Python where possible; process and filesystem boundaries are integration-tested.
- **Extensible:** storage, hashing, export, and policy boundaries are represented by small protocols.
- **Observable:** commands return actionable errors and emit structured event records when requested.

## MVP boundary

The MVP includes a Python library and CLI, a SQLite index with filesystem evidence bundles, SHA-256 hashing, directory manifests, environment redaction, run capture, integrity verification, replay planning, run diffing, OpenLineage export, in-toto-style export, Docker support, and CI tests. The MVP intentionally excludes remote storage, a hosted dashboard, automatic filesystem tracing, distributed orchestration, model registry features, and vendor-specific integrations.

## Advanced features

The next layer can add Ed25519 signatures, remote object storage adapters, Git metadata, OpenTelemetry spans, a web viewer, a policy file for required evidence, dataset statistics, and adapters for MLflow, DVC, and lakeFS. These features must consume the stable manifest rather than changing the core ledger semantics.

## Future roadmap

The long-term roadmap includes signed attestations, a GitHub Action that uploads evidence as workflow artifacts, encrypted evidence for sensitive environments, a plugin marketplace for framework adapters, and a server mode for teams that need retention and access control. None of these roadmap items are required for the MVP to be useful locally.

## Component architecture

```mermaid
flowchart LR
    CLI[CLI adapters] --> APP[Application services]
    APP --> DOMAIN[Domain model and policies]
    APP --> PROC[Process runner]
    APP --> HASH[Hashing strategies]
    APP --> STORE[Ledger repository]
    APP --> EXPORT[Exporter adapters]
    STORE --> DB[(SQLite index)]
    STORE --> FS[(Evidence bundles)]
    EXPORT --> OL[OpenLineage JSON]
    EXPORT --> IT[in-toto-style JSON]
```

### Layers

| Layer | Responsibility | Allowed dependencies |
|---|---|---|
| CLI | Parse arguments, format output, map errors to exit codes. | Application services only. |
| Application | Orchestrate record, inspect, verify, replay, diff, and export use cases. | Domain ports and standard library adapters. |
| Domain | Immutable run metadata, digest values, verification results, and policy decisions. | Python standard library. |
| Infrastructure | SQLite index, filesystem bundle store, subprocess execution, hashing, environment snapshot. | Standard library in MVP. |
| Export | Convert the canonical manifest into documented interchange formats. | Domain model and standard library. |

## Data model

Each run has a stable `run_id` derived from a random UUIDv4 in the MVP. The record is stored as a canonical JSON manifest under `ledger/runs/<run_id>/manifest.json`, with stdout, stderr, and optional report files beside it. The SQLite index stores searchable fields and points to the bundle; it is an index, not the source of truth.

```text
Run
├── run_id
├── schema_version
├── command.argv[]
├── working_directory
├── started_at / finished_at / duration_ms
├── exit_code
├── status
├── inputs[] -> ArtifactRef
├── outputs[] -> ArtifactRef
├── environment -> EnvironmentSnapshot
├── stdout_ref / stderr_ref
└── integrity -> ManifestDigest

ArtifactRef
├── path
├── kind (file|directory)
├── size_bytes
├── sha256
└── children[] (directory entries)
```

The canonical manifest excludes volatile fields from digest computation according to a documented canonicalization rule. This prevents a verification run from changing the identity of the evidence it is checking.

## Data flow

1. The CLI validates the command and declared paths.
2. The application creates a run context and captures a redacted environment snapshot.
3. The process runner executes the child without a shell, streams output to memory and evidence files, and records the exit status.
4. The artifact hasher computes digests for declared inputs and outputs after the process exits.
5. The repository writes the manifest and logs to a temporary directory, fsyncs where supported, and atomically renames the bundle into place.
6. The index transaction records the run summary.
7. The CLI prints the run ID and evidence location.

## Error flow

Errors are categorized so a user can act on them:

| Error class | Example | CLI response |
|---|---|---|
| Usage | Missing command or duplicate option. | Exit 2 with corrected syntax. |
| Validation | Declared input does not exist. | Exit 3 with path and remedy. |
| Execution | Child process exits non-zero. | Preserve child exit code and point to stderr evidence. |
| Integrity | Digest mismatch or malformed manifest. | Exit 4 with first mismatch. |
| Storage | Ledger cannot be written. | Exit 5 with filesystem diagnosis. |
| Internal | Unexpected invariant failure. | Exit 10 with a safe reference ID; no secrets. |

## Security model

ReproLedger treats command arguments, paths, file names, and environment values as untrusted input. It never invokes a shell, follows symlinks outside a declared root during recursive hashing, or writes outside the ledger directory for evidence files. The environment snapshot redacts names containing configurable patterns such as `TOKEN`, `PASSWORD`, `SECRET`, `API_KEY`, and `PRIVATE_KEY`. The default manifest stores metadata and digests, not file contents.

The MVP provides integrity verification through SHA-256 and canonical manifests. This detects accidental or post-capture modification but does not provide signer identity or non-repudiation. A signed-attestation adapter is a future feature and must use a well-defined key-management policy. The OpenLineage and in-toto-style exports are interoperability documents, not proof of authenticity by themselves.

## Performance strategy

The critical path is hashing declared artifacts and writing evidence. The MVP uses streaming reads, avoids loading entire files into memory, and stores directory entries in sorted order. It reports duration and byte counts so future optimizations can be measured. A benchmark fixture will measure hashing throughput for small files, large files, and nested directories; no performance claim is made without that benchmark.

## Extension strategy

The public manifest is versioned. New fields are additive, and exporters consume the domain model through adapters. A future plugin can provide a storage backend, a hasher, an exporter, or a framework recorder without changing the CLI contract. Plugins are not dynamically imported from arbitrary paths in the MVP; they must be explicitly installed and registered to reduce supply-chain risk.

## Verification plan

| Area | Verification |
|---|---|
| Domain | Unit tests for canonicalization, hashing, redaction, status mapping, and diff semantics. |
| Filesystem | Integration tests for atomic writes, nested directory hashing, missing paths, and tampering. |
| Process | Integration tests for success, non-zero exit, stdout/stderr capture, and argument boundaries. |
| CLI | End-to-end subprocess tests for record, list, inspect, verify, diff, replay, and export. |
| Security | Tests for shell metacharacters, path traversal, symlinks, redaction, and malformed JSON. |
| Packaging | Build/install test in a clean virtual environment and Docker smoke test. |
| CI | Matrix across supported Python versions with lint, type check, unit/integration tests, coverage, and dependency audit. |

## External standards and related tools

ReproLedger is intentionally complementary to existing projects. DVC documents data versioning, pipelines, and experiment management [1]. MLflow Tracking records parameters, code versions, metrics, and artifacts, locally or through a tracking server [2]. OpenLineage standardizes extensible lineage metadata around datasets, jobs, and runs [3]. lakeFS provides Git-like branching, commits, and merges over a data lake [4]. SLSA describes verifiable provenance for artifacts and explicitly separates provenance from the guarantee of reproducible builds [5]. in-toto provides reviewed attestation specifications for expressing supply-chain claims [6].

## References

[1]: https://doc.dvc.org/ "DVC Documentation"
[2]: https://mlflow.org/docs/latest/ml/tracking/ "MLflow Tracking Documentation"
[3]: https://openlineage.io/docs/ "OpenLineage Documentation"
[4]: https://docs.lakefs.io/ "lakeFS Documentation"
[5]: https://slsa.dev/spec/v1.1/provenance "SLSA Provenance"
[6]: https://in-toto.io/docs/specs/ "in-toto Specifications"
