"""Application services for recording, verifying, diffing, replaying, and exporting runs."""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .environment import capture_environment
from .errors import ValidationError
from .hashing import hash_declared_path, verify_artifact
from .models import ArtifactRef, RunRecord
from .runner import ExecutionResult, run_command
from .store import LedgerRepository


@dataclass(frozen=True)
class RecordResult:
    record: RunRecord
    bundle_path: Path


@dataclass(frozen=True)
class VerificationResult:
    run_id: str
    manifest_ok: bool
    artifact_checks: tuple[dict[str, str | bool], ...]

    @property
    def passed(self) -> bool:
        return self.manifest_ok and all(bool(item["ok"]) for item in self.artifact_checks)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "passed": self.passed,
            "manifest_ok": self.manifest_ok,
            "artifact_checks": list(self.artifact_checks),
        }


def _resolve_declared_paths(paths: Iterable[str], cwd: Path) -> list[Path]:
    resolved: list[Path] = []
    for value in paths:
        raw = Path(value)
        candidate = raw if raw.is_absolute() else cwd / raw
        resolved.append(candidate)
    return resolved


def _artifact_map(artifacts: Iterable[ArtifactRef]) -> dict[str, ArtifactRef]:
    return {item.path: item for item in artifacts}


def record_run(
    repository: LedgerRepository,
    command: tuple[str, ...],
    cwd: Path,
    input_paths: Iterable[str] = (),
    output_paths: Iterable[str] = (),
) -> RecordResult:
    """Record one command and its declared before/after artifacts."""

    cwd = cwd.expanduser().resolve()
    input_candidates = _resolve_declared_paths(input_paths, cwd)
    output_candidates = _resolve_declared_paths(output_paths, cwd)
    environment = capture_environment()
    input_refs = tuple(hash_declared_path(path, cwd) for path in input_candidates)
    execution: ExecutionResult = run_command(command, cwd)
    output_refs = tuple(hash_declared_path(path, cwd) for path in output_candidates)
    record = RunRecord(
        run_id=str(uuid.uuid4()),
        command=command,
        working_directory=str(cwd),
        started_at=execution.started_at,
        finished_at=execution.finished_at,
        duration_ms=execution.duration_ms,
        exit_code=execution.exit_code,
        status=execution.status,
        inputs=input_refs,
        outputs=output_refs,
        environment=environment,
        stdout_file="stdout.log",
        stderr_file="stderr.log",
        tool_version="0.1.0",
    )
    bundle = repository.save(record, execution.stdout, execution.stderr)
    return RecordResult(record=record, bundle_path=bundle)


def verify_run(repository: LedgerRepository, run_id: str) -> VerificationResult:
    """Verify the manifest sidecar and every declared artifact."""

    record = repository.load(run_id)
    manifest_ok, manifest_reason = repository.verify_manifest_digest(run_id)
    checks: list[dict[str, str | bool]] = [
        {"path": "manifest.json", "ok": manifest_ok, "reason": manifest_reason}
    ]
    cwd = Path(record.working_directory)
    for artifact in (*record.inputs, *record.outputs):
        ok, reason = verify_artifact(artifact, cwd)
        checks.append({"path": artifact.path, "ok": ok, "reason": reason})
    return VerificationResult(
        run_id=run_id,
        manifest_ok=manifest_ok,
        artifact_checks=tuple(checks),
    )


def run_as_dict(repository: LedgerRepository, run_id: str) -> dict[str, Any]:
    """Return a parsed manifest as JSON-compatible data."""

    return repository.load(run_id).to_dict()


def diff_runs(repository: LedgerRepository, first_id: str, second_id: str) -> dict[str, Any]:
    """Compare stable evidence fields between two runs."""

    first = repository.load(first_id)
    second = repository.load(second_id)
    first_data = first.to_dict()
    second_data = second.to_dict()
    changed: dict[str, dict[str, Any]] = {}
    keys = (
        "command", "working_directory", "status", "exit_code",
        "environment", "inputs", "outputs",
    )
    for key in keys:
        if first_data[key] != second_data[key]:
            changed[key] = {"first": first_data[key], "second": second_data[key]}
    return {
        "first_run": first_id,
        "second_run": second_id,
        "identical_evidence": not changed,
        "changed": changed,
    }


def replay_plan(repository: LedgerRepository, run_id: str) -> dict[str, Any]:
    """Return a safe, non-executing replay plan."""

    record = repository.load(run_id)
    return {
        "run_id": run_id,
        "command": list(record.command),
        "working_directory": record.working_directory,
        "original_exit_code": record.exit_code,
        "note": "This command is a plan only. ReproLedger never executes replay implicitly.",
    }


def _lineage_artifact(artifact: ArtifactRef) -> dict[str, Any]:
    return {
        "namespace": "file://local",
        "name": artifact.path,
        "facets": {
            "reproledger_digest": {
                "_producer": "https://github.com/Alqudimi/reproledger",
                "sha256": artifact.sha256,
                "sizeBytes": artifact.size_bytes,
                "kind": artifact.kind,
            }
        },
    }


def export_openlineage(record: RunRecord) -> dict[str, Any]:
    """Create a portable OpenLineage-like event from a run manifest."""

    job_name = record.command[0] if record.command else "unknown"
    return {
        "eventType": "COMPLETE",
        "eventTime": record.finished_at,
        "producer": "https://github.com/Alqudimi/reproledger",
        "schemaURL": "https://openlineage.io/spec/1-0-5/OpenLineage.json",
        "run": {"runId": record.run_id},
        "job": {"namespace": "reproledger.local", "name": job_name},
        "inputs": [_lineage_artifact(item) for item in record.inputs],
        "outputs": [_lineage_artifact(item) for item in record.outputs],
        "facets": {
            "reproledger_run": {
                "_producer": "https://github.com/Alqudimi/reproledger",
                "runId": record.run_id,
                "exitCode": record.exit_code,
                "command": list(record.command),
            }
        },
    }


def export_intoto(record: RunRecord) -> dict[str, Any]:
    """Create an explicitly unsigned in-toto-style statement."""

    subjects = [
        {"name": item.path, "digest": {"sha256": item.sha256}}
        for item in record.outputs
    ]
    materials = [
        {"uri": item.path, "digest": {"sha256": item.sha256}}
        for item in record.inputs
    ]
    return {
        "_type": "https://in-toto.io/Statement/v1",
        "subject": subjects,
        "predicateType": "https://reproledger.dev/attestations/run/v1",
        "predicate": {
            "runId": record.run_id,
            "command": list(record.command),
            "materials": materials,
            "byproducts": {
                "stdout": record.stdout_file,
                "stderr": record.stderr_file,
                "exitCode": record.exit_code,
            },
            "metadata": {
                "startedAt": record.started_at,
                "finishedAt": record.finished_at,
                "workingDirectory": record.working_directory,
            },
            "unsigned": True,
            "note": "This statement carries integrity metadata but no signer identity.",
        },
    }


def export_run(repository: LedgerRepository, run_id: str, format_name: str) -> dict[str, Any]:
    """Export a run using a supported interchange format."""

    record = repository.load(run_id)
    if format_name == "openlineage":
        return export_openlineage(record)
    if format_name == "intoto":
        return export_intoto(record)
    raise ValidationError("format must be one of: openlineage, intoto")


def json_text(value: Any) -> str:
    """Stable pretty JSON for terminal output and exported files."""

    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
