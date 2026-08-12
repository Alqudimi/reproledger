"""Immutable domain models and JSON conversion helpers."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

SCHEMA_VERSION = 1


@dataclass(frozen=True)
class ArtifactRef:
    """A deterministic reference to a declared file or directory."""

    path: str
    kind: str
    size_bytes: int
    sha256: str
    children: tuple[ArtifactRef, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "path": self.path,
            "kind": self.kind,
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
        }
        if self.kind == "directory":
            result["children"] = [child.to_dict() for child in self.children]
        return result


@dataclass(frozen=True)
class EnvironmentSnapshot:
    """Stable execution facts with sensitive variables already redacted."""

    os_name: str
    python_version: str
    executable: str
    variables: Mapping[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "os": self.os_name,
            "python_version": self.python_version,
            "executable": self.executable,
            "variables": dict(sorted(self.variables.items())),
        }


@dataclass(frozen=True)
class RunRecord:
    """The canonical evidence record for one command execution."""

    run_id: str
    command: tuple[str, ...]
    working_directory: str
    started_at: str
    finished_at: str
    duration_ms: int
    exit_code: int
    status: str
    inputs: tuple[ArtifactRef, ...]
    outputs: tuple[ArtifactRef, ...]
    environment: EnvironmentSnapshot
    stdout_file: str
    stderr_file: str
    tool_version: str
    schema_version: int = SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "command": list(self.command),
            "working_directory": self.working_directory,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "duration_ms": self.duration_ms,
            "exit_code": self.exit_code,
            "status": self.status,
            "inputs": [item.to_dict() for item in self.inputs],
            "outputs": [item.to_dict() for item in self.outputs],
            "environment": self.environment.to_dict(),
            "stdout_file": self.stdout_file,
            "stderr_file": self.stderr_file,
            "tool_version": self.tool_version,
        }


def artifact_from_dict(data: Mapping[str, Any]) -> ArtifactRef:
    """Parse an artifact and validate its structural shape."""

    kind = str(data.get("kind", ""))
    children = tuple(
        artifact_from_dict(child)
        for child in (data.get("children") or [])
    )
    return ArtifactRef(
        path=str(data["path"]),
        kind=kind,
        size_bytes=int(data["size_bytes"]),
        sha256=str(data["sha256"]),
        children=children,
    )


def run_from_dict(data: Mapping[str, Any]) -> RunRecord:
    """Parse a manifest into the immutable domain model."""

    environment = data.get("environment") or {}
    return RunRecord(
        run_id=str(data["run_id"]),
        command=tuple(str(item) for item in data["command"]),
        working_directory=str(data["working_directory"]),
        started_at=str(data["started_at"]),
        finished_at=str(data["finished_at"]),
        duration_ms=int(data["duration_ms"]),
        exit_code=int(data["exit_code"]),
        status=str(data["status"]),
        inputs=tuple(artifact_from_dict(item) for item in data.get("inputs", [])),
        outputs=tuple(artifact_from_dict(item) for item in data.get("outputs", [])),
        environment=EnvironmentSnapshot(
            os_name=str(environment.get("os", "unknown")),
            python_version=str(environment.get("python_version", "unknown")),
            executable=str(environment.get("executable", "unknown")),
            variables={
                str(key): str(value)
                for key, value in (environment.get("variables") or {}).items()
            },
        ),
        stdout_file=str(data.get("stdout_file", "stdout.log")),
        stderr_file=str(data.get("stderr_file", "stderr.log")),
        tool_version=str(data.get("tool_version", "unknown")),
        schema_version=int(data.get("schema_version", SCHEMA_VERSION)),
    )
