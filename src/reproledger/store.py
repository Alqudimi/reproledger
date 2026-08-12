"""Filesystem evidence bundles backed by a small SQLite search index."""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .canonical import canonical_text, sha256_bytes
from .errors import StorageError, ValidationError
from .models import RunRecord, run_from_dict

_RUN_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")


class LedgerRepository:
    """Persist canonical manifests and provide indexed lookup."""

    def __init__(self, root: Path) -> None:
        self.root = root.expanduser()
        self.runs_dir = self.root / "runs"
        self.db_path = self.root / "ledger.sqlite3"

    def initialize(self) -> None:
        try:
            self.runs_dir.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(self.db_path) as connection:
                connection.execute(
                    """
                    CREATE TABLE IF NOT EXISTS runs (
                        run_id TEXT PRIMARY KEY,
                        manifest_path TEXT NOT NULL,
                        status TEXT NOT NULL,
                        started_at TEXT NOT NULL,
                        finished_at TEXT NOT NULL,
                        exit_code INTEGER NOT NULL,
                        command_json TEXT NOT NULL
                    )
                    """
                )
                connection.execute(
                    "CREATE INDEX IF NOT EXISTS idx_runs_started_at ON runs(started_at DESC)"
                )
        except OSError as exc:
            raise StorageError(f"Cannot initialize ledger at '{self.root}': {exc}") from exc
        except sqlite3.Error as exc:
            raise StorageError(f"Cannot initialize ledger index: {exc}") from exc

    def _validate_run_id(self, run_id: str) -> None:
        if not _RUN_ID.fullmatch(run_id):
            raise ValidationError(f"Invalid run ID: '{run_id}'")

    def bundle_path(self, run_id: str) -> Path:
        self._validate_run_id(run_id)
        return self.runs_dir / run_id

    def save(self, record: RunRecord, stdout: str, stderr: str) -> Path:
        """Write a bundle atomically and index it after the bundle is complete."""

        self.initialize()
        final_dir = self.bundle_path(record.run_id)
        if final_dir.exists():
            raise StorageError(f"Run already exists: '{record.run_id}'")
        temp_dir = Path(tempfile.mkdtemp(prefix=f".{record.run_id}.", dir=self.runs_dir))
        try:
            manifest_text = canonical_text(record.to_dict())
            manifest_bytes = manifest_text.encode("utf-8")
            self._atomic_write(temp_dir / "manifest.json", manifest_bytes)
            self._atomic_write(
                temp_dir / record.stdout_file,
                stdout.encode("utf-8", errors="replace"),
            )
            self._atomic_write(
                temp_dir / record.stderr_file,
                stderr.encode("utf-8", errors="replace"),
            )
            self._atomic_write(
                temp_dir / "manifest.sha256",
                f"{sha256_bytes(manifest_bytes)}  manifest.json\n".encode("ascii"),
            )
            os.replace(temp_dir, final_dir)
            try:
                with sqlite3.connect(self.db_path) as connection:
                    connection.execute(
                        """
                        INSERT INTO runs
                        (
                            run_id, manifest_path, status, started_at,
                            finished_at, exit_code, command_json
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            record.run_id,
                            str(final_dir / "manifest.json"),
                            record.status,
                            record.started_at,
                            record.finished_at,
                            record.exit_code,
                            json.dumps(list(record.command), ensure_ascii=False),
                        ),
                    )
            except sqlite3.Error as exc:
                raise StorageError(f"Bundle saved but index update failed: {exc}") from exc
            return final_dir
        except OSError as exc:
            raise StorageError(f"Cannot write evidence bundle: {exc}") from exc
        finally:
            if temp_dir.exists():
                shutil.rmtree(temp_dir, ignore_errors=True)

    @staticmethod
    def _atomic_write(path: Path, data: bytes) -> None:
        path.write_bytes(data)
        try:
            with path.open("rb") as handle:
                os.fsync(handle.fileno())
        except OSError:
            pass

    def load(self, run_id: str) -> RunRecord:
        manifest_path = self.bundle_path(run_id) / "manifest.json"
        if not manifest_path.is_file():
            raise StorageError(f"Run manifest not found: '{run_id}'")
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            return run_from_dict(data)
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise StorageError(f"Cannot parse manifest for '{run_id}': {exc}") from exc

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        if limit < 1 or limit > 1000:
            raise ValidationError("limit must be between 1 and 1000")
        self.initialize()
        try:
            with sqlite3.connect(self.db_path) as connection:
                connection.row_factory = sqlite3.Row
                rows = connection.execute(
                    """
                    SELECT run_id, status, started_at, finished_at, exit_code, command_json
                    FROM runs ORDER BY started_at DESC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        except sqlite3.Error as exc:
            raise StorageError(f"Cannot query ledger index: {exc}") from exc
        result: list[dict[str, Any]] = []
        for row in rows:
            try:
                command = json.loads(row["command_json"])
            except json.JSONDecodeError:
                command = []
            result.append(
                {
                    "run_id": row["run_id"],
                    "status": row["status"],
                    "started_at": row["started_at"],
                    "finished_at": row["finished_at"],
                    "exit_code": row["exit_code"],
                    "command": command,
                }
            )
        return result

    def verify_manifest_digest(self, run_id: str) -> tuple[bool, str]:
        """Verify the sidecar digest without trusting manifest content."""

        bundle = self.bundle_path(run_id)
        manifest = bundle / "manifest.json"
        sidecar = bundle / "manifest.sha256"
        if not manifest.is_file() or not sidecar.is_file():
            return False, "Manifest or digest sidecar is missing"
        try:
            expected = sidecar.read_text(encoding="ascii").split()[0]
            actual = sha256_bytes(manifest.read_bytes())
        except (OSError, IndexError) as exc:
            return False, f"Cannot read manifest digest: {exc}"
        if expected != actual:
            return False, "Manifest digest mismatch"
        return True, "ok"

    def read_log(self, run_id: str, filename: str) -> str:
        if Path(filename).name != filename:
            raise ValidationError("Invalid log file name")
        path = self.bundle_path(run_id) / filename
        try:
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise StorageError(f"Cannot read evidence log: {exc}") from exc

    def now(self) -> str:
        """Return a UTC timestamp; kept on the repository for testable clock seams."""

        return datetime.now(UTC).isoformat().replace("+00:00", "Z")
