"""Safe subprocess execution without shell interpolation."""

from __future__ import annotations

import os
import subprocess
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .errors import ValidationError


@dataclass(frozen=True)
class ExecutionResult:
    started_at: str
    finished_at: str
    duration_ms: int
    exit_code: int
    stdout: str
    stderr: str

    @property
    def status(self) -> str:
        return "passed" if self.exit_code == 0 else "failed"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def run_command(command: Sequence[str], cwd: Path) -> ExecutionResult:
    """Run argv without a shell and capture output for the evidence bundle."""

    if not command or any(not str(item) for item in command):
        raise ValidationError("A non-empty command with non-empty arguments is required")
    if not cwd.is_dir():
        raise ValidationError(f"Working directory does not exist: '{cwd}'")

    started_at = _utc_now()
    start_clock = time.perf_counter()
    try:
        completed = subprocess.run(
            [str(item) for item in command],
            cwd=str(cwd),
            env=os.environ.copy(),
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        exit_code = completed.returncode
        stdout = completed.stdout
        stderr = completed.stderr
    except FileNotFoundError as exc:
        exit_code = 127
        stdout = ""
        stderr = f"Unable to start command: {exc}"
    except OSError as exc:
        exit_code = 126
        stdout = ""
        stderr = f"Unable to execute command: {exc}"

    duration_ms = max(0, round((time.perf_counter() - start_clock) * 1000))
    return ExecutionResult(
        started_at=started_at,
        finished_at=_utc_now(),
        duration_ms=duration_ms,
        exit_code=exit_code,
        stdout=stdout,
        stderr=stderr,
    )
