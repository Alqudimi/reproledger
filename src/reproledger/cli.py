"""Command-line interface for ReproLedger."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .errors import ReproLedgerError, StorageError, ValidationError
from .service import (
    diff_runs,
    export_run,
    json_text,
    record_run,
    replay_plan,
    run_as_dict,
    verify_run,
)
from .store import LedgerRepository


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reproledger",
        description="Create portable, verifiable evidence for local software and data runs.",
    )
    parser.add_argument(
        "--ledger",
        type=Path,
        default=Path(".reproledger"),
        help="Ledger directory (default: .reproledger)",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="action", required=True)

    commands.add_parser("init", help="Initialize a ledger directory")

    run_parser = commands.add_parser("run", help="Record and execute a command")
    run_parser.add_argument(
        "--cwd", type=Path, default=Path.cwd(), help="Command working directory"
    )
    run_parser.add_argument("--input", action="append", default=[], help="Declared input path")
    run_parser.add_argument("--output", action="append", default=[], help="Declared output path")
    run_parser.add_argument("argv", nargs=argparse.REMAINDER, help="Command after --")

    list_parser = commands.add_parser("list", help="List recent runs")
    list_parser.add_argument("--limit", type=int, default=20)

    inspect_parser = commands.add_parser("inspect", help="Print a run manifest")
    inspect_parser.add_argument("run_id")

    verify_parser = commands.add_parser("verify", help="Verify manifest and artifact integrity")
    verify_parser.add_argument("run_id")

    diff_parser = commands.add_parser("diff", help="Compare two run manifests")
    diff_parser.add_argument("first_run")
    diff_parser.add_argument("second_run")

    replay_parser = commands.add_parser("replay", help="Print a non-executing replay plan")
    replay_parser.add_argument("run_id")

    export_parser = commands.add_parser("export", help="Export a run to an interchange format")
    export_parser.add_argument("run_id")
    export_parser.add_argument("--format", choices=("openlineage", "intoto"), required=True)
    export_parser.add_argument("--output", type=Path, help="Write JSON to a file instead of stdout")

    return parser


def _repository(path: Path) -> LedgerRepository:
    return LedgerRepository(path)


def _command_without_separator(command: Sequence[str]) -> tuple[str, ...]:
    values = tuple(command)
    if values and values[0] == "--":
        values = values[1:]
    if not values:
        raise ValidationError(
            "Provide a command after '--', for example: reproledger run -- python script.py"
        )
    return values


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    repository = _repository(args.ledger)
    try:
        if args.action == "init":
            repository.initialize()
            print(f"Initialized ReproLedger at {repository.root}")
            return 0
        if args.action == "run":
            result = record_run(
                repository,
                _command_without_separator(args.argv),
                args.cwd,
                args.input,
                args.output,
            )
            print(json_text({
                "run_id": result.record.run_id,
                "status": result.record.status,
                "exit_code": result.record.exit_code,
                "bundle": str(result.bundle_path),
            }), end="")
            return result.record.exit_code
        if args.action == "list":
            print(json_text(repository.list_runs(args.limit)), end="")
            return 0
        if args.action == "inspect":
            print(json_text(run_as_dict(repository, args.run_id)), end="")
            return 0
        if args.action == "verify":
            verification = verify_run(repository, args.run_id)
            print(json_text(verification.to_dict()), end="")
            return 0 if verification.passed else 4
        if args.action == "diff":
            print(json_text(diff_runs(repository, args.first_run, args.second_run)), end="")
            return 0
        if args.action == "replay":
            print(json_text(replay_plan(repository, args.run_id)), end="")
            return 0
        if args.action == "export":
            payload = json_text(export_run(repository, args.run_id, args.format))
            if args.output:
                args.output.write_text(payload, encoding="utf-8")
                print(f"Wrote {args.output}")
            else:
                print(payload, end="")
            return 0
        parser.error("Unknown command")
    except ReproLedgerError as exc:
        print(f"error: {exc}", file=sys.stderr)
        if isinstance(exc, StorageError):
            return 5
        return 3
    except OSError as exc:
        print(f"error: filesystem operation failed: {exc}", file=sys.stderr)
        return 5
    except Exception as exc:  # pragma: no cover - final safety net for CLI users
        print(f"error: unexpected failure: {exc}", file=sys.stderr)
        return 10
    return 0
