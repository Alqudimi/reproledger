# ReproLedger

[![CI](https://github.com/Alqudimi/reproledger/actions/workflows/ci.yml/badge.svg)](https://github.com/Alqudimi/reproledger/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

> **Evidence, not claims.** A local-first, portable evidence ledger for software, data, and AI runs.

ReproLedger turns an ordinary command into a verifiable evidence bundle. It records the exact argument vector, execution environment, declared inputs and outputs, SHA-256 digests, exit status, duration, and captured logs. The ledger is designed for local experiments, data transformations, benchmarks, build checks, and CI jobs that need a small, inspectable audit trail without a hosted tracking server.

## Why ReproLedger exists

A green terminal line is not a reproducibility story. When a run is reviewed later, teams need to answer: **what ran, against which inputs, with which environment, and what did it produce?** Existing platforms such as MLflow, DVC, lakeFS, and OpenLineage solve important parts of this problem at larger operational scopes. ReproLedger focuses on the missing small boundary: a portable evidence record that can be created and verified from a local shell.

ReproLedger is intentionally complementary rather than a replacement. DVC documents data versioning, pipelines, and experiment management [1]. MLflow Tracking records parameters, code versions, metrics, and artifacts locally or through a tracking server [2]. OpenLineage standardizes lineage metadata around datasets, jobs, and runs [3]. lakeFS provides Git-like data branching and commits for data lakes [4]. ReproLedger produces a compact evidence boundary that can feed those ecosystems later.

## Core capabilities

| Capability | What it does |
|---|---|
| Record | Runs a command without a shell and stores a complete evidence manifest. |
| Declare | Hashes only explicitly declared inputs and outputs, avoiding accidental full-disk capture. |
| Verify | Recomputes the manifest and artifact digests and reports the first actionable mismatch. |
| Inspect | Prints canonical JSON that is easy to archive, diff, or consume from another tool. |
| Compare | Shows whether two runs have identical evidence and which stable fields changed. |
| Replay plan | Prints a non-executing replay plan; replay is never implicit. |
| Export | Emits OpenLineage-style and explicitly unsigned in-toto-style JSON. |
| Protect | Redacts secret-looking environment variables and rejects symlink artifacts by default. |

## Quick start

ReproLedger requires Python 3.11 or newer and has no runtime dependencies.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install .

reproledger init
printf 'hello\n' > input.txt
printf '%s\n' 'from pathlib import Path; Path("output.txt").write_text(Path("input.txt").read_text().upper())' > transform.py

reproledger run \
  --input input.txt \
  --output output.txt \
  -- python transform.py
```

The command prints a run ID and the evidence bundle location. Verify it offline:

```bash
reproledger list
reproledger verify RUN_ID
reproledger inspect RUN_ID
reproledger replay RUN_ID
reproledger export RUN_ID --format openlineage --output openlineage.json
reproledger export RUN_ID --format intoto --output attestation.json
```

The default ledger directory is `.reproledger`. Use `--ledger /path/to/ledger` before the subcommand to select another location.

## Evidence layout

```text
.reproledger/
├── ledger.sqlite3                 # Search index; not the source of truth
└── runs/<run-id>/
    ├── manifest.json              # Canonical, versioned evidence record
    ├── manifest.sha256            # Digest of manifest.json
    ├── stdout.log
    └── stderr.log
```

The manifest stores metadata and digests, not the contents of declared files. A directory digest is a sorted tree digest, and file reads are streamed in bounded chunks. The SQLite file is an index for `list`; a copied run bundle remains inspectable as a portable artifact.

## Architecture

```mermaid
flowchart LR
    CLI[CLI] --> APP[Application services]
    APP --> DOMAIN[Domain models and policies]
    APP --> RUNNER[Safe subprocess runner]
    APP --> HASH[Streaming hashers]
    APP --> STORE[Ledger repository]
    STORE --> DB[(SQLite index)]
    STORE --> BUNDLE[(Portable evidence bundle)]
    APP --> EXPORT[Standards exporters]
```

The implementation is intentionally layered. The domain model is immutable and serializes to a versioned manifest. Application services coordinate the use cases. Infrastructure adapters handle subprocesses, hashing, SQLite, and filesystem writes. Exporters consume the canonical model and cannot change the ledger semantics.

Read the complete design in [`docs/architecture.md`](docs/architecture.md), including requirements, data flow, error flow, security model, performance strategy, and extension points.

## Security posture

ReproLedger treats command arguments, paths, and environment values as untrusted input. Commands are executed with `shell=False`; shell metacharacters are never interpolated. Declared symlinks and symlinks inside directories are rejected to avoid ambiguous capture. Environment names containing patterns such as `TOKEN`, `PASSWORD`, `SECRET`, `API_KEY`, and `PRIVATE_KEY` are redacted by default. The default manifest stores metadata and digests rather than file contents.

SHA-256 verification detects accidental or post-capture modification. It does **not** provide signer identity, non-repudiation, or a guarantee that a future run will be bit-for-bit reproducible. The in-toto-style export is explicitly marked unsigned. Signed attestations and key-management policy are future features, not hidden assumptions.

Please report security issues privately according to [`SECURITY.md`](SECURITY.md).

## Testing and quality

The repository includes unit, integration, CLI, failure-path, tampering, redaction, and export tests. Run the local checks with:

```bash
python -m unittest discover -s tests -v
python -m compileall -q src tests
```

The CI workflow runs a Python-version matrix, formatting/lint checks, type checking, tests with coverage, packaging, and a dependency audit. No quality badge is presented as evidence until the corresponding workflow has actually run on GitHub.

## Docker

The image is intentionally small and stateless. It is useful for checking a mounted workspace or running ReproLedger in CI:

```bash
docker build -t reproledger:local .
docker run --rm -v "$PWD:/workspace" -w /workspace reproledger:local --help
```

A Compose smoke-test is available through `docker compose run --rm reproledger --help`.

## Development

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m unittest discover -s tests -v
ruff check src tests
mypy src/reproledger
```

Keep public manifest changes additive and update `schema_version` only when a migration or compatibility decision is documented. New storage or export integrations should be adapters around the stable domain model.

## Roadmap

The next milestones are signed Ed25519 attestations, a GitHub Action for uploading evidence bundles, Git metadata capture, OpenTelemetry integration, remote storage adapters, dataset statistics, and an optional read-only web viewer. The MVP deliberately avoids remote services, automatic filesystem tracing, distributed orchestration, and model registry behavior.

## Contributing

Contributions are welcome. Start with [`CONTRIBUTING.md`](CONTRIBUTING.md), read the architecture document, add a regression test for behavior changes, and keep pull requests focused. The project uses conventional commit prefixes where practical and requires the CI checks to remain meaningful.

## License

ReproLedger is released under the [MIT License](LICENSE).

## References

[1]: https://doc.dvc.org/ "DVC Documentation"
[2]: https://mlflow.org/docs/latest/ml/tracking/ "MLflow Tracking Documentation"
[3]: https://openlineage.io/docs/ "OpenLineage Documentation"
[4]: https://docs.lakefs.io/ "lakeFS Documentation"
