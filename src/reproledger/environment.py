"""Safe environment snapshotting with conservative secret redaction."""

from __future__ import annotations

import os
import platform
import re
import sys
from collections.abc import Mapping

from .models import EnvironmentSnapshot

_SECRET_NAME = re.compile(
    r"(?:token|secret|password|passwd|api[_-]?key|private[_-]?key|credential|auth)",
    re.IGNORECASE,
)
_PRIVATE_VALUE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
_MAX_VALUE_LENGTH = 4096


def redact_environment(environ: Mapping[str, str]) -> dict[str, str]:
    """Return a sorted, bounded environment snapshot with secrets redacted."""

    result: dict[str, str] = {}
    for name, value in environ.items():
        key = str(name)
        raw_value = str(value)
        if _SECRET_NAME.search(key) or _PRIVATE_VALUE.search(raw_value):
            result[key] = "<redacted>"
        elif len(raw_value) > _MAX_VALUE_LENGTH:
            result[key] = f"<truncated:{len(raw_value)}>"
        else:
            result[key] = raw_value
    return dict(sorted(result.items()))


def capture_environment(environ: Mapping[str, str] | None = None) -> EnvironmentSnapshot:
    """Capture stable runtime facts and a redacted environment mapping."""

    source = os.environ if environ is None else environ
    return EnvironmentSnapshot(
        os_name=platform.platform(),
        python_version=platform.python_version(),
        executable=sys.executable,
        variables=redact_environment(source),
    )
