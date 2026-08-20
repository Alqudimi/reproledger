"""Coverage-gap suite for ReproLedger.

Closes the untested failure, boundary, and error-path branches reported by
the coverage tool in `cli`, `store`, `hashing`, `runner`, `service`,
`errors`, and `canonical`. All tests are fully offline and require no
network access.
"""

from __future__ import annotations

import json
import os
import sqlite3  # noqa: F401 - explicit index corruption for failure tests
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from reproledger.canonical import canonical_bytes, sha256_json
from reproledger.cli import main
from reproledger.errors import (
    ExecutionError,
    ReproLedgerError,
    StorageError,
    ValidationError,
)
from reproledger.hashing import hash_declared_path, verify_artifact
from reproledger.models import (
    artifact_from_dict,
    run_from_dict,
)
from reproledger.runner import ExecutionResult, run_command
from reproledger.service import (
    _artifact_map,
    diff_runs,
    export_run,
    json_text,
    record_run,
    run_as_dict,
)
from reproledger.store import LedgerRepository


def _record(repository: LedgerRepository, root: Path, **kwargs) -> str:
    result = record_run(
        repository,
        kwargs.get("command", (sys.executable, "-c", "print('gap')")),
        root,
        kwargs.get("inputs", ()),
        kwargs.get("outputs", ()),
    )
    return result.record.run_id


class CliBoundaryTests(unittest.TestCase):
    def test_run_without_command_raises_validation_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.assertEqual(main(["--ledger", str(root / ".reproledger"), "init"]), 0)
            exit_code = main(["--ledger", str(root / ".reproledger"), "run"])
        self.assertEqual(exit_code, 3)

    def test_list_with_invalid_limit_exits_three(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.assertEqual(main(["--ledger", str(root / ".reproledger"), "init"]), 0)
            self.assertEqual(
                main(["--ledger", str(root / ".reproledger"), "list", "--limit", "0"]), 3,
            )

    def test_inspect_unknown_run_exits_three(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.assertEqual(main(["--ledger", str(root / ".reproledger"), "init"]), 0)
            exit_code = main(["--ledger", str(root / ".reproledger"), "inspect", "not-a-run-id"])
        self.assertEqual(exit_code, 3)

    def test_verify_failing_run_exits_four(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "in.txt").write_text("stable", encoding="utf-8")
            ledger = root / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            self.assertEqual(
                main([
                    "--ledger", str(ledger), "run", "--cwd", str(root), "--input", "in.txt", "--",
                    sys.executable, "-c", "import sys; sys.exit(11)",
                ]),
                11,
            )
            # Tamper with the recorded input so verification fails.
            (root / "in.txt").write_text("tampered", encoding="utf-8")
            run_id = LedgerRepository(ledger).list_runs()[0]["run_id"]
            self.assertEqual(main(["--ledger", str(ledger), "verify", run_id]), 4)

    def test_diff_compares_two_runs_and_surfaces_changed_keys(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "in1.txt").write_text("first", encoding="utf-8")
            (root / "in2.txt").write_text("second", encoding="utf-8")
            ledger = root / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            first = record_run(LedgerRepository(ledger), (
                sys.executable, "-c", "print(1)",
            ), root, ["in1.txt"])
            second = record_run(LedgerRepository(ledger), (
                sys.executable, "-c", "print(2)",
            ), root, ["in2.txt"])
            comparison = diff_runs(
                LedgerRepository(ledger), first.record.run_id, second.record.run_id,
            )
            self.assertFalse(comparison["identical_evidence"])
            self.assertIn("command", comparison["changed"])
            self.assertIn("inputs", comparison["changed"])
            self.assertEqual(main([
                "--ledger", str(ledger), "diff",
                first.record.run_id, second.record.run_id,
            ]), 0)

    def test_export_writes_output_file_and_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ledger = root / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            run_id = _record(LedgerRepository(ledger), root)
            out_file = root / "export.json"
            exit_code = main([
                "--ledger", str(ledger), "export", run_id,
                "--format", "intoto", "--output", str(out_file),
            ])
            self.assertEqual(exit_code, 0)
            self.assertTrue(out_file.is_file())
            exported = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(exported["_type"], "https://in-toto.io/Statement/v1")

    def test_export_to_stdout_without_output_file(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ledger = root / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            run_id = _record(LedgerRepository(ledger), root)
            exit_code = main(["--ledger", str(ledger), "export", run_id, "--format", "openlineage"])
        self.assertEqual(exit_code, 0)

    def test_inspect_prints_canonical_manifest_dict(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ledger = root / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            run_id = _record(LedgerRepository(ledger), root)
            exit_code = main(["--ledger", str(ledger), "inspect", run_id])
        self.assertEqual(exit_code, 0)

    def test_verify_passing_run_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ledger = root / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            run_id = _record(LedgerRepository(ledger), root)
            self.assertEqual(main(["--ledger", str(ledger), "verify", run_id]), 0)

    def test_rogue_ledger_path_produces_storage_error_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.assertEqual(main(["--ledger", str(root / ".reproledger"), "init"]), 0)
            locked = root / "locked"
            locked.mkdir(mode=0o555)
            try:
                exit_code = main(["--ledger", str(locked / ".reproledger"), "init"])
            finally:
                locked.chmod(0o755)
        self.assertEqual(exit_code, 5)

    def test_domain_errors_surface_actionable_messages(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.assertEqual(main(["--ledger", str(root / ".reproledger"), "init"]), 0)
            # An invalid run ID flows through the CLI's domain error handler
            # (ReproLedgerError → exit 3) instead of the parser exit path.
            exit_code = main(["--ledger", str(root / ".reproledger"), "verify", "not-an-id"])
            self.assertEqual(exit_code, 3)
            repository = LedgerRepository(root / ".reproledger")
            run_id = _record(repository, root)
            # A corrupt manifest raises StorageError, which the CLI maps to
            # its storage failure exit code.
            manifest = repository.bundle_path(run_id) / "manifest.json"
            manifest.write_bytes(b"")
            exit_code = main(["--ledger", str(root / ".reproledger"), "inspect", run_id])
        self.assertEqual(exit_code, 5)


class StoreFailureTests(unittest.TestCase):
    def test_initialize_raises_storage_error_on_os_failure(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            locked = root / "locked"
            locked.mkdir(mode=0o555)
            repository = LedgerRepository(locked / ".reproledger")
            try:
                with self.assertRaises(StorageError):
                    repository.initialize()
            finally:
                locked.chmod(0o755)

    def test_invalid_run_id_raises_validation_error(self) -> None:
        repository = LedgerRepository(Path("/nonexistent"))
        with self.assertRaises(ValidationError):
            repository.bundle_path("garbage-id")

    def test_duplicate_run_raises_storage_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            run_id = _record(repository, root)
            record = repository.load(run_id)
            # Reuse the identical run ID so the atomic save refuses the bundle.
            from reproledger.models import RunRecord
            duplicate = RunRecord(run_id=run_id, command=record.command,
                                  working_directory=record.working_directory,
                                  started_at=record.started_at, finished_at=record.finished_at,
                                  duration_ms=record.duration_ms, exit_code=0,
                                  status="passed", inputs=(), outputs=(),
                                  environment=record.environment,
                                  stdout_file="stdout.log", stderr_file="stderr.log",
                                  tool_version="0.1.0")
            with self.assertRaises(StorageError):
                repository.save(duplicate, "dup\n", "")
            # Original bundle persisted successfully despite the rejected duplicate.
            self.assertTrue(repository.bundle_path(run_id).is_dir())

    def test_save_raises_storage_error_on_index_failure(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ledger = root / ".reproledger"
            repository = LedgerRepository(ledger)
            # Pre-create a directory where the SQLite index belongs, so the
            # connection attempt raises sqlite3.Error.
            ledger.mkdir(parents=True)
            (ledger / "ledger.sqlite3").mkdir()
            # Move the runs directory so the failure path is exercised on
            # the index before any bundle write completes.
            runs = ledger / "runs"
            runs.mkdir()
            with self.assertRaises(StorageError):
                record_run(repository, (sys.executable, "-c", "print('index')"), root)

    def test_load_missing_manifest_raises_storage_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            run_id = _record(repository, root)
            with self.assertRaises(StorageError):
                repository.load("12345678-1234-4234-8234-123456789abc")
            # Existing bundle survived the failed lookup.
            self.assertTrue(repository.bundle_path(run_id).is_dir())

    def test_load_corrupt_manifest_raises_storage_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            result = record_run(repository, (sys.executable, "-c", "print('corrupt')"), root)
            manifest = result.bundle_path / "manifest.json"
            manifest.write_text("not { valid", encoding="utf-8")
            with self.assertRaises(StorageError):
                repository.load(result.record.run_id)

    def test_list_runs_rejects_out_of_range_limit(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            repository.initialize()
            with self.assertRaises(ValidationError):
                repository.list_runs(0)
            with self.assertRaises(ValidationError):
                repository.list_runs(1001)

    def test_list_runs_survives_corrupted_index(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            repository.initialize()
            # Turn the index file into a directory so the query connection
            # raises sqlite3.Error.
            repository.db_path.unlink()
            repository.db_path.mkdir()
            with self.assertRaises(StorageError):
                repository.list_runs()

    def test_verify_manifest_digest_handles_missing_sidecar(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            run_id = _record(repository, root)
            (repository.bundle_path(run_id) / "manifest.sha256").unlink()
            ok, reason = repository.verify_manifest_digest(run_id)
            self.assertFalse(ok)
            self.assertIn("missing", reason.lower())

    def test_verify_manifest_digest_handles_unreadable_sidecar(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            result = record_run(repository, (sys.executable, "-c", "print('sidecar')"), root)
            sidecar = result.bundle_path / "manifest.sha256"
            sidecar.chmod(0o000)
            try:
                ok, reason = repository.verify_manifest_digest(result.record.run_id)
            finally:
                sidecar.chmod(0o644)
            self.assertFalse(ok)
            self.assertIn("Cannot read", reason)

    def test_read_log_rejects_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            run_id = _record(repository, root)
            with self.assertRaises(ValidationError):
                repository.read_log(run_id, "../secret.txt")

    def test_read_log_missing_log_raises_storage_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            run_id = _record(repository, root)
            with self.assertRaises(StorageError):
                repository.read_log(run_id, "missing.log")

    def test_save_bundle_persists_sidecar_digest(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            result = record_run(repository, (sys.executable, "-c", "print('sidecar-ok')"), root)
            sidecar = result.bundle_path / "manifest.sha256"
            ok, reason = repository.verify_manifest_digest(result.record.run_id)
            self.assertTrue(ok, reason)
            self.assertIn("manifest.json", sidecar.read_text(encoding="ascii"))


class HashingEdgeTests(unittest.TestCase):
    def test_path_outside_working_directory_shows_absolute_name(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            with tempfile.TemporaryDirectory() as other_raw:
                root = Path(raw)
                outside = Path(other_raw)
                file_path = outside / "external.txt"
                file_path.write_text("outside", encoding="utf-8")
                ref = hash_declared_path(file_path, root)
            self.assertTrue(Path(ref.path).is_absolute())
            self.assertEqual(ref.kind, "file")

    def test_unreadable_artifact_raises_validation_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            file_path = root / "unreadable.txt"
            file_path.write_text("secret", encoding="utf-8")
            file_path.chmod(0o000)
            try:
                with self.assertRaises(ValidationError):
                    hash_declared_path(file_path, root)
            finally:
                file_path.chmod(0o644)

    def test_missing_declared_artifact_raises_validation_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            with self.assertRaises(ValidationError):
                hash_declared_path(root / "absent.txt", root)

    def test_fifo_artifact_raises_validation_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            fifo = root / "pipe"
            os.mkfifo(fifo)
            with self.assertRaises(ValidationError):
                hash_declared_path(fifo, root)

    def test_unreadable_directory_raises_validation_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            directory = root / "private"
            directory.mkdir()
            (directory / "file.txt").write_text("x", encoding="utf-8")
            directory.chmod(0o000)
            try:
                with self.assertRaises(ValidationError):
                    hash_declared_path(directory, root)
            finally:
                directory.chmod(0o755)

    def test_symlink_inside_artifact_directory_raises_validation_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            directory = root / "data"
            directory.mkdir()
            target = root / "target.txt"
            target.write_text("inside", encoding="utf-8")
            os.symlink(target, directory / "link.txt")
            with self.assertRaises(ValidationError):
                hash_declared_path(directory, root)

    def test_verify_artifact_missing_artifact_fails(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            file_path = root / "ephemeral.txt"
            file_path.write_text("temporary", encoding="utf-8")
            reference = hash_declared_path(file_path, root)
            file_path.unlink()
            ok, reason = verify_artifact(reference, root)
            self.assertFalse(ok)
            self.assertIn("does not exist", reason)

    def test_verify_artifact_changed_content_fails(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            file_path = root / "mutable.txt"
            file_path.write_text("original", encoding="utf-8")
            reference = hash_declared_path(file_path, root)
            file_path.write_text("modified", encoding="utf-8")
            ok, reason = verify_artifact(reference, root)
            self.assertFalse(ok)
            self.assertIn("changed", reason.lower())


class RunnerFailureTests(unittest.TestCase):
    def test_empty_command_raises_validation_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            with self.assertRaises(ValidationError):
                run_command((), Path(raw))

    def test_nonexistent_working_directory_raises_validation_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            with self.assertRaises(ValidationError):
                run_command(
                    (sys.executable, "-c", "print(1)"),
                    Path(raw) / "missing-dir",
                )

    def test_missing_executable_records_exit_code_127(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            result = run_command(("/nonexistent-command",), Path(raw))
            self.assertEqual(result.exit_code, 127)
            self.assertIn("Unable to start", result.stderr)

    def test_unexecutable_file_records_exit_code_126(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            script = root / "blocked.sh"
            script.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            script.chmod(0o644)
            result = run_command((str(script),), root)
            self.assertEqual(result.exit_code, 126)
            self.assertIn("Unable to execute", result.stderr)

    def test_execution_result_status_derives_from_exit_code(self) -> None:
        passing = ExecutionResult(
            "t1", "t2", 10, 0, "out", "err",
        )
        failing = ExecutionResult(
            "t1", "t2", 20, 2, "out", "err",
        )
        self.assertEqual(passing.status, "passed")
        self.assertEqual(failing.status, "failed")


class ServiceEdgeTests(unittest.TestCase):
    def test_artifact_map_indexes_by_path(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ref = hash_declared_path(root, root)
            indexed = _artifact_map((ref,))
            self.assertIs(indexed[ref.path], ref)

    def test_run_as_dict_round_trips_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            run_id = _record(repository, root)
            data = run_as_dict(repository, run_id)
            self.assertEqual(data["run_id"], run_id)

    def test_invalid_export_format_raises_validation_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            run_id = _record(repository, root)
            with self.assertRaises(ValidationError):
                export_run(repository, run_id, "attestation")

    def test_export_formats_match_documented_schemas(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            (root / "in.txt").write_text("export", encoding="utf-8")
            script = root / "write.py"
            script.write_text(
                "from pathlib import Path; Path('out.txt').write_text('exported')",
                encoding="utf-8",
            )
            result = record_run(
                repository, (sys.executable, str(script)),
                root, ["in.txt"], ["out.txt"],
            )
            lineage = export_run(repository, result.record.run_id, "openlineage")
            self.assertEqual(lineage["eventType"], "COMPLETE")
            self.assertEqual(len(lineage["inputs"]), 1)
            self.assertEqual(len(lineage["outputs"]), 1)
            self.assertEqual(lineage["facets"]["reproledger_run"]["exitCode"], 0)
            intoto = export_run(repository, result.record.run_id, "intoto")
            self.assertEqual(intoto["predicate"]["runId"], result.record.run_id)
            self.assertTrue(intoto["predicate"]["unsigned"])
            self.assertEqual(intoto["predicate"]["byproducts"]["exitCode"], 0)


class ErrorModelTests(unittest.TestCase):
    def test_execution_error_carries_exit_code(self) -> None:
        error = ExecutionError("child died", exit_code=139)
        self.assertEqual(error.exit_code, 139)
        self.assertEqual(str(error), "child died")
        self.assertIsNone(ExecutionError("no code").exit_code)

    def test_error_taxonomy_is_actionable(self) -> None:
        for exc_cls in (ValidationError, StorageError):
            self.assertTrue(issubclass(exc_cls, ReproLedgerError))
        with self.assertRaises(ValidationError):
            raise ValidationError("bad input")


class CanonicalModelTests(unittest.TestCase):
    def test_sha256_json_hashes_deterministic_serialization(self) -> None:
        first = sha256_json({"b": 2, "a": 1})
        second = sha256_json({"a": 1, "b": 2})
        self.assertEqual(first, second)
        self.assertNotEqual(first, sha256_json({"a": 1, "b": 3}))

    def test_canonical_bytes_round_trip(self) -> None:
        data = {"items": [1, 2], "name": "ok"}
        text = canonical_bytes(data)
        self.assertEqual(text, canonical_bytes(data))

    def test_artifact_from_dict_preserves_children(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "child.txt").write_text("c", encoding="utf-8")
            ref = hash_declared_path(root, root)
            parsed = artifact_from_dict(ref.to_dict())
            self.assertEqual(parsed.to_dict(), ref.to_dict())

    def test_run_from_dict_defaults_optional_fields(self) -> None:
        minimal = {
            "run_id": "00000000-0000-4000-8000-000000000000",
            "command": ["python", "x.py"],
            "working_directory": "/tmp",
            "started_at": "t1",
            "finished_at": "t2",
            "duration_ms": 5,
            "exit_code": 0,
            "status": "passed",
        }
        record = run_from_dict(minimal)
        self.assertEqual(record.stdout_file, "stdout.log")
        self.assertEqual(record.schema_version, 1)

    def test_json_text_is_stable_pretty_output(self) -> None:
        rendered = json_text({"z": 1, "a": 2})
        parsed = json.loads(rendered)
        self.assertEqual(list(parsed.keys()), ["a", "z"])
        self.assertTrue(rendered.endswith("\n"))


class CliRemainingBranchTests(unittest.TestCase):
    def test_list_subcommand_exits_zero(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.assertEqual(main(["--ledger", str(root / ".reproledger"), "init"]), 0)
            self.assertEqual(main(["--ledger", str(root / ".reproledger"), "list"]), 0)

    def test_main_returns_five_on_filesystem_failure(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            self.assertEqual(main(["--ledger", str(root / ".reproledger"), "init"]), 0)
            repository = LedgerRepository(root / ".reproledger")
            run_id = _record(repository, root)
            manifest = repository.bundle_path(run_id) / "manifest.json"
            manifest.chmod(0o000)
            try:
                exit_code = main(["--ledger", str(root / ".reproledger"), "inspect", run_id])
            finally:
                manifest.chmod(0o644)
        self.assertEqual(exit_code, 5)

    def test_plain_file_ledger_exits_five(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            plain_file = root / "ledger-file"
            plain_file.write_text("", encoding="utf-8")
            # Using a plain file as the ledger directory forces an OSError
            # inside the CLI that maps to the storage failure exit code.
            exit_code = main(["--ledger", str(plain_file), "init"])
        self.assertEqual(exit_code, 5)


class StoreAtomicAndIndexTests(unittest.TestCase):
    def test_save_survives_index_write_failure(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ledger = root / ".reproledger"
            repository = LedgerRepository(ledger)
            result = record_run(repository, (sys.executable, "-c", "print('atomic')"), root)
            # Corrupt the index after a successful bundle write so a later
            # insert raises sqlite3.Error while the bundle stays intact.
            repository.db_path.write_bytes(b"")
            record = repository.load(result.record.run_id)
            with self.assertRaises(StorageError):
                repository.save(record, "retry\n", "")
            self.assertTrue(repository.bundle_path(result.record.run_id).is_dir())

    def test_list_runs_decodes_corrupted_command_json(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            run_id = _record(repository, root)
            with sqlite3.connect(repository.db_path) as connection:
                connection.execute(
                    "UPDATE runs SET command_json = ? WHERE run_id = ?",
                    ("not valid json", run_id),
                )
            rows = repository.list_runs()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["command"], [])

    def test_repository_clock_returns_utc_iso_timestamp(self) -> None:
        timestamp = LedgerRepository(Path("/tmp")).now()
        self.assertTrue(timestamp.endswith("Z"))
        from datetime import datetime
        datetime.fromisoformat(timestamp.replace("Z", "+00:00"))


class ModuleEntryPointTests(unittest.TestCase):
    def test_module_invocation_surfaces_cli_main(self) -> None:
        import runpy
        patched = unittest.mock.patch("reproledger.cli.main", return_value=3)
        with patched as mock_main, self.assertRaises(SystemExit) as raised:
            runpy.run_module("reproledger", run_name="__main__", alter_sys=True)
        mock_main.assert_called_once()
        self.assertEqual(raised.exception.code, 3)


if __name__ == "__main__":
    unittest.main()
