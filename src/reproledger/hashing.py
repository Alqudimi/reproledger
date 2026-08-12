"""Streaming, deterministic hashing for declared artifacts."""

from __future__ import annotations

import hashlib
from pathlib import Path

from .canonical import canonical_bytes, sha256_bytes
from .errors import ValidationError
from .models import ArtifactRef

_CHUNK_SIZE = 1024 * 1024


def _display_path(path: Path, base_dir: Path) -> str:
    """Represent a path relative to the recorded working directory when possible."""

    resolved = path.resolve()
    base = base_dir.resolve()
    try:
        relative = resolved.relative_to(base)
        return relative.as_posix() or "."
    except ValueError:
        return resolved.as_posix()


def _hash_file(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    try:
        with path.open("rb") as handle:
            while chunk := handle.read(_CHUNK_SIZE):
                size += len(chunk)
                digest.update(chunk)
    except OSError as exc:
        raise ValidationError(f"Cannot read artifact '{path}': {exc}") from exc
    return size, digest.hexdigest()


def hash_declared_path(path: Path, base_dir: Path) -> ArtifactRef:
    """Hash one explicitly declared path without following symlinks."""

    if path.is_symlink():
        raise ValidationError(f"Symlinks are not accepted as declared artifacts: '{path}'")
    if not path.exists():
        raise ValidationError(f"Declared artifact does not exist: '{path}'")

    display = _display_path(path, base_dir)
    if path.is_file():
        size, digest = _hash_file(path)
        return ArtifactRef(path=display, kind="file", size_bytes=size, sha256=digest)
    if not path.is_dir():
        raise ValidationError(f"Unsupported artifact type: '{path}'")

    children: list[ArtifactRef] = []
    total_size = 0
    try:
        entries = sorted(path.iterdir(), key=lambda item: item.name)
    except OSError as exc:
        raise ValidationError(f"Cannot enumerate artifact directory '{path}': {exc}") from exc
    for child in entries:
        if child.is_symlink():
            raise ValidationError(
                f"Symlinks are not accepted inside artifact directories: '{child}'"
            )
        child_ref = hash_declared_path(child, base_dir)
        children.append(child_ref)
        total_size += child_ref.size_bytes

    tree_digest = sha256_bytes(canonical_bytes([child.to_dict() for child in children]))
    return ArtifactRef(
        path=display,
        kind="directory",
        size_bytes=total_size,
        sha256=tree_digest,
        children=tuple(children),
    )


def verify_artifact(reference: ArtifactRef, base_dir: Path) -> tuple[bool, str]:
    """Re-hash one artifact and return a pass/fail reason."""

    actual_path = base_dir / Path(reference.path)
    try:
        current = hash_declared_path(actual_path, base_dir)
    except ValidationError as exc:
        return False, str(exc)
    if current.to_dict() != reference.to_dict():
        return False, f"Artifact changed: '{reference.path}'"
    return True, "ok"
