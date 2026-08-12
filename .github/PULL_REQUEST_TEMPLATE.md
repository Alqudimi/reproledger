## What changed?

Describe the behavior or documentation change and the user problem it addresses.

## Verification

- [ ] `ruff check src tests`
- [ ] `mypy src/reproledger`
- [ ] `python -m unittest discover -s tests -v`
- [ ] Packaging or Docker checks run when relevant

## Compatibility and security

- [ ] Public manifest behavior is backward compatible, or `schema_version` and migration notes were updated.
- [ ] No secrets, private datasets, or sensitive evidence bundles are included.
- [ ] Error paths and failure behavior are covered by tests.

## Documentation

List updated documentation, CLI help, or changelog entries.
