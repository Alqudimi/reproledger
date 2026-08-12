from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from reproledger.cli import main
from reproledger.environment import redact_environment
from reproledger.errors import ValidationError
from reproledger.hashing import hash_declared_path, verify_artifact
from reproledger.service import diff_runs, export_run, record_run, verify_run
from reproledger.store import LedgerRepository


class ReproLedgerTests(unittest.TestCase):
    def test_symlink_artifacts_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            target = root / "target.txt"
            link = root / "link.txt"
            target.write_text("safe", encoding="utf-8")
            os.symlink(target, link)
            with self.assertRaises(ValidationError):
                hash_declared_path(link, root)

    def test_environment_redacts_secrets_and_bounds_values(self) -> None:
        snapshot = redact_environment({
            "SAFE": "value",
            "API_TOKEN": "do-not-store",
            "LONG": "x" * 5000,
            "PRIVATE": "-----BEGIN RSA PRIVATE KEY-----",
        })
        self.assertEqual(snapshot["SAFE"], "value")
        self.assertEqual(snapshot["API_TOKEN"], "<redacted>")
        self.assertEqual(snapshot["PRIVATE"], "<redacted>")
        self.assertEqual(snapshot["LONG"], "<truncated:5000>")

    def test_directory_hash_is_deterministic_and_detects_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            data = root / "data"
            data.mkdir()
            (data / "a.txt").write_text("a", encoding="utf-8")
            (data / "b.txt").write_text("b", encoding="utf-8")
            first = hash_declared_path(data, root)
            second = hash_declared_path(data, root)
            self.assertEqual(first.to_dict(), second.to_dict())
            (data / "b.txt").write_text("changed", encoding="utf-8")
            ok, reason = verify_artifact(first, root)
            self.assertFalse(ok)
            self.assertIn("changed", reason.lower())

    def test_record_verify_export_and_diff(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "input.txt").write_text("hello", encoding="utf-8")
            repository = LedgerRepository(root / ".reproledger")
            command = (
                sys.executable,
                "-c",
                (
                    "from pathlib import Path; "
                    "Path('output.txt').write_text(Path('input.txt').read_text().upper())"
                ),
            )
            first = record_run(repository, command, root, ["input.txt"], ["output.txt"])
            verification = verify_run(repository, first.record.run_id)
            self.assertTrue(verification.passed, verification.to_dict())
            self.assertEqual(
                export_run(repository, first.record.run_id, "openlineage")["eventType"],
                "COMPLETE",
            )
            intoto = export_run(repository, first.record.run_id, "intoto")
            self.assertTrue(intoto["predicate"]["unsigned"])

            (root / "output.txt").write_text("tampered", encoding="utf-8")
            failed_verification = verify_run(repository, first.record.run_id)
            self.assertFalse(failed_verification.passed)
            self.assertTrue(any(not item["ok"] for item in failed_verification.artifact_checks))

            second = record_run(repository, command, root, ["input.txt"], ["output.txt"])
            comparison = diff_runs(repository, first.record.run_id, second.record.run_id)
            self.assertIn("first_run", comparison)
            self.assertTrue(comparison["identical_evidence"])

    def test_failed_child_process_is_recorded_with_logs(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            command = (sys.executable, "-c", "import sys; print('failure'); sys.exit(7)")
            result = record_run(repository, command, root)
            self.assertEqual(result.record.status, "failed")
            self.assertEqual(result.record.exit_code, 7)
            self.assertIn("failure", repository.read_log(result.record.run_id, "stdout.log"))
            self.assertTrue((result.bundle_path / "manifest.sha256").is_file())

    def test_cli_end_to_end_returns_actionable_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            ledger = root / ".reproledger"
            self.assertEqual(main(["--ledger", str(ledger), "init"]), 0)
            self.assertEqual(
                main([
                    "--ledger", str(ledger), "run", "--cwd", str(root), "--",
                    sys.executable, "-c", "print('cli-ok')",
                ]),
                0,
            )
            rows = LedgerRepository(ledger).list_runs()
            self.assertEqual(len(rows), 1)
            run_id = rows[0]["run_id"]
            self.assertEqual(main(["--ledger", str(ledger), "verify", run_id]), 0)
            self.assertEqual(main(["--ledger", str(ledger), "replay", run_id]), 0)

    def test_manifest_tampering_is_detected(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            result = record_run(repository, (sys.executable, "-c", "print('manifest')"), root)
            manifest_path = result.bundle_path / "manifest.json"
            manifest_path.write_text(
                manifest_path.read_text(encoding="utf-8") + " ", encoding="utf-8"
            )
            verification = verify_run(repository, result.record.run_id)
            self.assertFalse(verification.passed)
            self.assertEqual(verification.artifact_checks[0]["reason"], "Manifest digest mismatch")

    def test_json_manifest_is_parseable(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            repository = LedgerRepository(root / ".reproledger")
            result = record_run(repository, (sys.executable, "-c", "print('json')"), root)
            manifest = json.loads(
                (result.bundle_path / "manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(manifest["run_id"], result.record.run_id)
            self.assertEqual(manifest["schema_version"], 1)


if __name__ == "__main__":
    unittest.main()
