"""Domain-specific exceptions used to produce actionable CLI errors."""


class ReproLedgerError(Exception):
    """Base class for expected, user-actionable failures."""


class UsageError(ReproLedgerError):
    """The command line invocation is invalid."""


class ValidationError(ReproLedgerError):
    """A declared path or manifest value is invalid."""


class ExecutionError(ReproLedgerError):
    """The child process failed to start or exited unsuccessfully."""

    def __init__(self, message: str, exit_code: int | None = None) -> None:
        super().__init__(message)
        self.exit_code = exit_code


class IntegrityError(ReproLedgerError):
    """A manifest or artifact failed integrity verification."""


class StorageError(ReproLedgerError):
    """The ledger could not be read or written safely."""
