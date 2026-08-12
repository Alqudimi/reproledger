# Troubleshooting

## `Declared artifact does not exist`

The path supplied to `--input` or `--output` is resolved relative to `--cwd`. Confirm that the input exists before the command starts and that the output is created before the command exits. Use an absolute path only when the artifact intentionally lives outside the working directory.

## `Symlinks are not accepted`

The MVP rejects symbolic links to avoid recording ambiguous content or following a link outside the declared workspace. Declare the real file or directory instead. A future policy adapter may support explicitly bounded symlink handling.

## `Manifest digest mismatch`

The manifest or its sidecar was modified after capture. Inspect the bundle with version control or restore the original evidence bundle. Do not overwrite the sidecar to make verification pass; that would hide the integrity failure.

## `Artifact changed`

One of the declared inputs or outputs differs from the content recorded at capture time. `verify` names the first mismatching path. If the change is intentional, record a new run instead of editing the old manifest.

## The child command fails

ReproLedger preserves the child exit code in the manifest and captures stdout and stderr. Read the evidence logs, run the command directly in the recorded working directory, and inspect the exact `command` array from `inspect`. A failed run can still be valuable evidence; it is not silently converted into success.

## Export trust boundary

OpenLineage-style and in-toto-style exports are portable JSON documents. In version 0.1 they are explicitly unsigned. A verifier can check the hashes embedded in the export against the local evidence, but cannot infer signer identity or trust from the JSON alone.

## Sharing evidence safely

Review `manifest.json`, `stdout.log`, and `stderr.log` before sharing. Redaction is conservative and pattern-based; it cannot identify every secret or personal value. Use a dedicated ledger directory and declare only necessary paths.
