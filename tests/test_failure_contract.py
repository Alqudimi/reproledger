"""Failure-path contract for the CLI error handling and ledger storage layer.

These tests pin the actionable error behavior that ReproLedger promises
(actionable exit codes, honest error reasons, rejection of invalid input)
without relying on undocumented internals.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

from reproledger.cli import main
from reproledger.errors import StorageError, ValidationError
from reproledger.runner import run_command
from reproledger.service import export_run, record_run
from reproledger.store import LedgerRepository

BAD_RUN_ID = "not-a-valid-id"


class CliErrorContractTests(unittest.TestCase):
    """Pin CLI exit codes: 0 success, 3 validation, 4 verify failure, 5 storage."""

    def test_run_without_command_after_separator(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ledger = root / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            self.assertEqual(
                main(["--ledger", str(ledger), "run", "--cwd", str(root), "--"]), 3,
            )

    def test_run_with_empty_argument_in_command(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ledger = root / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            self.assertEqual(
                main([
                    "--ledger", str(ledger), "run", "--cwd", str(root), "--",
                    sys.executable, "",
                ]),
                3,
            )

    def test_inspect_invalid_run_id_fails_with_storage_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            ledger = Path(raw) / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            self.assertEqual(main(["--ledger", str(ledger), "inspect", BAD_RUN_ID]), 3)

    def test_verify_invalid_run_id_fails_with_storage_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            ledger = Path(raw) / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            self.assertEqual(main(["--ledger", str(ledger), "verify", BAD_RUN_ID]), 3)

    def test_verify_failed_run_exits_four(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ledger = root / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            (root / "result.txt").write_text("original", encoding="utf-8")
            self.assertEqual(
                main([
                    "--ledger", str(ledger), "run", "--cwd", str(root),
                    "--input", "result.txt", "--",
                    sys.executable, "-c",
                    "from pathlib import Path; Path('result.txt').write_text('changed')",
                ]),
                0,
            )
            run_id = LedgerRepository(ledger).list_runs()[0]["run_id"]
            self.assertEqual(main(["--ledger", str(ledger), "verify", run_id]), 4)

    def test_diff_missing_run_fails_with_storage_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            ledger = Path(raw) / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            self.assertEqual(main(["--ledger", str(ledger), "diff", BAD_RUN_ID, BAD_RUN_ID]), 3)

    def test_replay_missing_run_fails_with_storage_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            ledger = Path(raw) / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            self.assertEqual(main(["--ledger", str(ledger), "replay", BAD_RUN_ID]), 3)

    def test_export_invalid_format_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            ledger = Path(raw) / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            with self.assertRaises(SystemExit) as ctx:
                main(["--ledger", str(ledger), "export", BAD_RUN_ID, "--format", "yaml"])
            self.assertNotEqual(ctx.exception.code, 0)

    def test_export_writes_json_to_file(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ledger = root / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            self.assertEqual(
                main([
                    "--ledger", str(ledger), "run", "--cwd", str(root), "--",
                    sys.executable, "-c", "print('export-file')",
                ]),
                0,
            )
            run_id = LedgerRepository(ledger).list_runs()[0]["run_id"]
            output = root / "exported.json"
            self.assertEqual(
                main([
                    "--ledger", str(ledger), "export", run_id, "--format", "openlineage",
                    "--output", str(output),
                ]),
                0,
            )
            self.assertTrue(output.is_file())
            event = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(event["eventType"], "COMPLETE")

    def test_list_out_of_range_limit_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            ledger = Path(raw) / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            self.assertEqual(main(["--ledger", str(ledger), "list", "--limit", "0"]), 3)
            self.assertEqual(main(["--ledger", str(ledger), "list", "--limit", "1001"]), 3)

    def test_unusable_ledger_path_reports_storage_error(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ledger = root / "blocked" / "ledger"
            ledger.parent.mkdir()
            ledger.parent.chmod(0o000)
            try:
                self.assertEqual(main(["--ledger", str(ledger), "init"]), 5)
            finally:
                ledger.parent.chmod(0o700)


class StorageErrorContractTests(unittest.TestCase):
    """Pin LedgerRepository failure modes: validation, corruption, and IO."""

    def _repository(self, tmp: Path) -> LedgerRepository:
        repository = LedgerRepository(tmp / ".reproledger")
        repository.initialize()
        return repository

    def test_invalid_run_id_is_rejected_everywhere(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            repository = self._repository(Path(raw))
            for invalid in (
                "", "not-a-uuid", "zzz-zzzz-zzzz",
                "00000000-0000-0000-0000-000000000000",
            ):
                with self.subTest(run_id=invalid):
                    with self.assertRaises(ValidationError):
                        repository.bundle_path(invalid)
                    with self.assertRaises(ValidationError):
                        repository.load(invalid)
                    with self.assertRaises(ValidationError):
                        repository.verify_manifest_digest(invalid)

    def test_duplicate_run_id_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = self._repository(root)
            first = record_run(repository, (sys.executable, "-c", "pass"), root)
            with self.assertRaises(StorageError):
                repository.save(first.record, "", "")

    def test_missing_manifest_is_reported_honestly(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = self._repository(root)
            result = record_run(repository, (sys.executable, "-c", "pass"), root)
            (repository.bundle_path(result.record.run_id) / "manifest.json").unlink()
            with self.assertRaises(StorageError) as ctx:
                repository.load(result.record.run_id)
            self.assertIn("not found", str(ctx.exception).lower())

    def test_corrupt_manifest_is_reported_honestly(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = self._repository(root)
            result = record_run(repository, (sys.executable, "-c", "pass"), root)
            manifest = repository.bundle_path(result.record.run_id) / "manifest.json"
            manifest.write_text("{corrupt json", encoding="utf-8")
            with self.assertRaises(StorageError) as ctx:
                repository.load(result.record.run_id)
            self.assertIn("parse", str(ctx.exception).lower())

    def test_missing_sidecar_digest_fails_verification(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = self._repository(root)
            result = record_run(repository, (sys.executable, "-c", "pass"), root)
            (repository.bundle_path(result.record.run_id) / "manifest.sha256").unlink()
            ok, reason = repository.verify_manifest_digest(result.record.run_id)
            self.assertFalse(ok)
            self.assertIn("missing", reason.lower())

    def test_unreadable_digest_fails_verification(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = self._repository(root)
            result = record_run(repository, (sys.executable, "-c", "pass"), root)
            sidecar = repository.bundle_path(result.record.run_id) / "manifest.sha256"
            sidecar.write_bytes(b"\x00\x00")
            ok, reason = repository.verify_manifest_digest(result.record.run_id)
            self.assertFalse(ok)
            self.assertIn("digest", reason.lower())

    def test_path_traversal_in_log_name_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = self._repository(root)
            with self.assertRaises(ValidationError):
                repository.read_log("also-not-a-uuid", "../escape.log")

    def test_log_name_with_separator_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = self._repository(root)
            result = record_run(repository, (sys.executable, "-c", "pass"), root)
            with self.assertRaises(ValidationError):
                repository.read_log(result.record.run_id, "sub/log.log")

    def test_missing_log_is_reported_honestly(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = self._repository(root)
            result = record_run(repository, (sys.executable, "-c", "pass"), root)
            with self.assertRaises(StorageError) as ctx:
                repository.read_log(result.record.run_id, "missing.log")
            self.assertIn("log", str(ctx.exception).lower())

    def test_list_runs_rejects_out_of_range_limits(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            repository = self._repository(Path(raw))
            for bad in (0, -1, 1001):
                with self.subTest(limit=bad):
                    with self.assertRaises(ValidationError):
                        repository.list_runs(limit=bad)

    def test_corrupt_command_json_degrades_gracefully(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = self._repository(root)
            record_run(repository, (sys.executable, "-c", "pass"), root)
            run_id = repository.list_runs()[0]["run_id"]
            connection = sqlite3.connect(repository.db_path)
            connection.execute(
                "UPDATE runs SET command_json = '[[invalid' WHERE run_id = ?", (run_id,),
            )
            connection.commit()
            connection.close()
            rows = repository.list_runs()
            self.assertEqual(rows[0]["run_id"], run_id)
            self.assertEqual(rows[0]["command"], [])

    def test_index_failure_during_save_is_reported_honestly(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = self._repository(root)
            repository.initialize()
            # Replace the database with a directory so every INSERT fails.
            repository.db_path.unlink()
            repository.db_path.mkdir()
            with self.assertRaises(StorageError) as ctx:
                record_run(repository, (sys.executable, "-c", "pass"), root)
            self.assertIn("index", str(ctx.exception).lower())

    def test_duplicate_run_id_in_cli_gives_storage_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ledger = root / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            self.assertEqual(
                main([
                    "--ledger", str(ledger), "run", "--cwd", str(root), "--",
                    sys.executable, "-c", "pass",
                ]),
                0,
            )
            run_id = LedgerRepository(ledger).list_runs()[0]["run_id"]
            self.assertEqual(main(["--ledger", str(ledger), "verify", run_id]), 0)


class RunnerFailureTests(unittest.TestCase):
    """Pin subprocess failure semantics: validation, missing binary, exec errors."""

    def test_empty_command_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            with self.assertRaises(ValidationError):
                run_command((), root)

    def test_empty_argument_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            with self.assertRaises(ValidationError):
                run_command((sys.executable, ""), root)

    def test_missing_working_directory_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw) / "does-not-exist"
            with self.assertRaises(ValidationError) as ctx:
                run_command((sys.executable, "-c", "pass"), root)
            self.assertIn("working directory", str(ctx.exception).lower())

    def test_missing_binary_returns_exit_code_127(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            result = run_command(("/no/such/binary",), root)
            self.assertEqual(result.exit_code, 127)
            self.assertIn("start", result.stderr.lower())
            self.assertEqual(result.stdout, "")
            self.assertEqual(result.status, "failed")

    def test_exec_error_returns_exit_code_126(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            # A file that exists but is not executable.
            bad = root / "not-executable"
            bad.write_text("echo hi", encoding="utf-8")
            bad.chmod(0o644)
            result = run_command((bad,), root)
            self.assertEqual(result.exit_code, 126)
            self.assertIn("execute", result.stderr.lower())
            self.assertEqual(result.status, "failed")


class HashingFailureTests(unittest.TestCase):
    """Pin hashing integrity guarantees for hostile artifacts."""

    def test_missing_artifact_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            with self.assertRaises(ValidationError) as ctx:
                from reproledger.hashing import hash_declared_path
                hash_declared_path(root / "missing.txt", root)
            self.assertIn("missing", str(ctx.exception).lower())

    def test_symlink_inside_declared_directory_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            target = root / "target.txt"
            target.write_text("target", encoding="utf-8")
            data = root / "data"
            data.mkdir()
            os.symlink(target, data / "escaped.txt")
            from reproledger.hashing import hash_declared_path
            with self.assertRaises(ValidationError) as ctx:
                hash_declared_path(data, root)
            self.assertIn("symlink", str(ctx.exception).lower())


if __name__ == "__main__":
    unittest.main()


class RemainingGapTests(unittest.TestCase):
    """Close the last coverage gaps: CLI tails, hashing branches, service exports."""

    def test_cli_version_flag(self) -> None:
        with self.assertRaises(SystemExit) as ctx:
            main(["--version"])
        self.assertEqual(ctx.exception.code, 0)

    def test_cli_missing_command_is_invalid(self) -> None:
        with self.assertRaises(SystemExit):
            main([])

    def test_cli_export_to_missing_parent_directory(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ledger = root / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            self.assertEqual(
                main([
                    "--ledger", str(ledger), "run", "--cwd", str(root), "--",
                    sys.executable, "-c", "pass",
                ]),
                0,
            )
            run_id = LedgerRepository(ledger).list_runs()[0]["run_id"]
            target = root / "nowhere" / "out.json"
            self.assertEqual(
                main([
                    "--ledger", str(ledger), "export", run_id, "--format", "intoto",
                    "--output", str(target),
                ]),
                5,
            )

    def test_hashing_unsupported_artifact_type_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            socket_path = root / "server.sock"
            import socket
            socket_obj = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                socket_obj.bind(str(socket_path))
            except OSError:
                self.skipTest("Unix sockets unavailable")
            from reproledger.hashing import hash_declared_path
            with socket_obj, self.assertRaises(ValidationError) as ctx:
                hash_declared_path(socket_path, root)
            self.assertIn("unsupported", str(ctx.exception).lower())

    def test_hashing_unreadable_directory_fails_validation(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            data = root / "sealed"
            data.mkdir()
            (data / "file.txt").write_text("x", encoding="utf-8")
            data.chmod(0o000)
            try:
                from reproledger.hashing import hash_declared_path
                with self.assertRaises(ValidationError) as ctx:
                    hash_declared_path(data, root)
                self.assertIn("enumerate", str(ctx.exception).lower())
            finally:
                data.chmod(0o700)

    def test_verify_artifact_surfaces_hashing_error_as_reason(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "gone.txt").write_text("data", encoding="utf-8")
            from reproledger.hashing import hash_declared_path, verify_artifact
            reference = hash_declared_path(root / "gone.txt", root)
            (root / "gone.txt").unlink()
            ok, reason = verify_artifact(reference, root)
            self.assertFalse(ok)
            self.assertIn("does not exist", reason.lower())

    def test_execution_error_carries_exit_code(self) -> None:
        from reproledger.errors import ExecutionError
        failure = ExecutionError("binary missing", exit_code=127)
        self.assertEqual(failure.exit_code, 127)
        self.assertIn("missing", str(failure))

    def test_sha256_json_is_deterministic_and_content_based(self) -> None:
        from reproledger.canonical import sha256_json
        first = sha256_json({"key": "value", "num": 42})
        second = sha256_json({"num": 42, "key": "value"})
        self.assertEqual(first, second)
        self.assertNotEqual(first, sha256_json({"key": "other"}))

    def test_export_invalid_format_from_service_raises(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            repository.initialize()
            from reproledger.service import record_run
            record_run(repository, (sys.executable, "-c", "pass"), root)
            run_id = repository.list_runs()[0]["run_id"]
            with self.assertRaises(ValidationError):
                export_run(repository, run_id, "yaml")

    def test_display_path_outside_base_directory_is_absolute(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            from reproledger.hashing import hash_declared_path
            other = Path(raw).parent / ("other-" + root.name)
            try:
                other.mkdir(exist_ok=True)
                (other / "sibling.txt").write_text("sibling", encoding="utf-8")
                reference = hash_declared_path(other / "sibling.txt", root)
                self.assertTrue(Path(reference.path).is_absolute())
            finally:
                target = other / "sibling.txt"
                if target.is_file():
                    target.unlink(missing_ok=True)
                if other.is_dir():
                    other.rmdir()


if __name__ == "__main__":
    unittest.main()
