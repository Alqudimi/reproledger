"""Canonical JSON helpers used for stable manifests and digests."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_bytes(value: Any) -> bytes:
    """Serialize JSON deterministically with UTF-8 and no insignificant spaces."""

    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def canonical_text(value: Any) -> str:
    """Return canonical JSON text with a trailing newline for files."""

    return canonical_bytes(value).decode("utf-8") + "\n"


def sha256_bytes(data: bytes) -> str:
    """Hash bytes using SHA-256 and return lowercase hexadecimal."""

    return hashlib.sha256(data).hexdigest()


def sha256_json(value: Any) -> str:
    """Hash a JSON-compatible value using canonical serialization."""

    return sha256_bytes(canonical_bytes(value))
