# Contributing to ReproLedger

Thank you for helping make reproducibility evidence easier to collect and verify.

## Before opening an issue

Search existing issues and read [`docs/architecture.md`](docs/architecture.md). A useful issue explains the user problem, the expected behavior, the current behavior, and a minimal reproduction. Do not include credentials, private datasets, or sensitive evidence bundles.

## Development setup

ReproLedger supports Python 3.11 and newer.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m unittest discover -s tests -v
ruff check src tests
mypy src/reproledger
```

## Pull requests

Keep a pull request focused on one behavior or a closely related set of changes. Add a regression test for every bug fix and update the documentation when the CLI, manifest format, security posture, or compatibility behavior changes. Do not add a dependency without documenting the engineering reason and its maintenance impact.

Public manifest changes must be additive where possible. If a breaking change is necessary, update `schema_version`, document the migration, and add fixtures covering old and new representations. Security-sensitive changes require a threat explanation in the pull request.

## Commit messages

Use a concise conventional prefix when it helps reviewers understand intent, for example `feat: add OpenLineage exporter`, `fix: reject symlink artifacts`, `docs: clarify replay safety`, or `test: cover malformed sidecar`. Avoid messages such as `update`, `fix stuff`, or `final project`.

## Code review standards

Reviewers look for clear boundaries, deterministic behavior, actionable errors, tests for failure paths, and no secrets in code or fixtures. A green test run is necessary but not sufficient; the change must also preserve the documented security model and portability of evidence bundles.

## Release process

Releases are tagged from the default branch after CI passes. Update `CHANGELOG.md`, verify the version in `src/reproledger/__init__.py` and `pyproject.toml`, and include a short migration note when the manifest schema changes.
