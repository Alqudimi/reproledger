# Security Policy

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x | Yes |
| Older versions | No |

## Security model

ReproLedger is a local command-line tool. It executes the exact argument vector supplied by the user with `shell=False`, stores declared metadata and digests, and captures child output in a local evidence bundle. It does not upload evidence, contact a remote service, or infer a user's authorization to run a command.

The MVP redacts environment variables whose names look like tokens, secrets, passwords, API keys, credentials, or private keys. This is a defense in depth measure, not a guarantee that every secret is detected. Users must review captured evidence before sharing it.

The MVP provides integrity checking with SHA-256. It does not provide signer identity, non-repudiation, confidentiality, or a guarantee of reproducible builds. Do not treat an unsigned export as a trusted attestation.

## Reporting a vulnerability

Please do not open a public issue for an undisclosed vulnerability. Use GitHub's private security advisory workflow for this repository when available. Include a clear description, affected version, reproduction steps that do not contain secrets, impact, and a suggested mitigation if known.

If private reporting is unavailable, contact the repository owner through the private contact method configured on GitHub. Never include real API keys, passwords, private datasets, or production evidence bundles in a report.

## Response expectations

The maintainer will acknowledge a valid report as soon as practical, investigate the impact, and coordinate a fix or mitigation. Public disclosure timing will be considered after a fix is available and affected users have a reasonable opportunity to upgrade.

## Safe usage guidance

Use a dedicated ledger directory for sensitive work, inspect `manifest.json` and logs before sharing them, declare only the files required for the run, and keep the ledger out of source control unless the evidence is intentionally public. Avoid recording commands that print credentials or personal data.
