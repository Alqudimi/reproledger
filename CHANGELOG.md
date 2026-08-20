# Changelog

All notable changes to ReproLedger are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow semantic versioning where practical.

## [Unreleased]

### Added

- Coverage-gap suite closing untested failure and boundary branches in the CLI, evidence store, artifact hashing, command runner, and export pipelines.
- Adversarial tests for invalid run IDs, tampered manifests, corrupted SQLite indexes, symlink and unreadable artifacts, unexecutable commands, path traversal, and out-of-range limits.

## [0.1.0] - 2026-08-12

### Added

- Local-first SQLite index with portable filesystem evidence bundles.
- Safe command execution without shell interpolation.
- Explicit input and output artifact declarations with deterministic SHA-256 hashing.
- Canonical versioned JSON manifests and sidecar manifest digests.
- Redacted environment snapshots with bounded values.
- CLI commands for `init`, `run`, `list`, `inspect`, `verify`, `diff`, `replay`, and `export`.
- OpenLineage-style and explicitly unsigned in-toto-style exporters.
- Unit, integration, CLI, tampering, failure-path, and security-oriented tests.
- Documentation, contribution policy, security policy, Docker image, Compose smoke test, and CI workflow.

[0.1.0]: https://github.com/Alqudimi/reproledger/releases/tag/v0.1.0
