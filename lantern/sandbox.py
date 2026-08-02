

from pathlib import Path


class SandboxViolation(Exception):
    """Raised whenever a requested path would leave the working desk."""
    pass


def safe_path(base_dir: Path, user_path: str) -> Path:
    """
    Resolve `user_path` relative to `base_dir` and guarantee the result
    stays inside base_dir. Raises SandboxViolation otherwise.

    Works for paths that don't exist yet (e.g. new output files) by
    resolving the nearest existing parent instead of the file itself.
    """
    base_dir = base_dir.resolve()

    candidate = (base_dir / user_path) if not Path(user_path).is_absolute() else Path(user_path)

    resolved = _resolve_maybe_missing(candidate)

    try:
        resolved.relative_to(base_dir)
    except ValueError:
        raise SandboxViolation(
            f"Refused: '{user_path}' resolves outside the working desk ({base_dir})."
        )

    return resolved


def _resolve_maybe_missing(path: Path) -> Path:
    """Resolve a path even if it (or its final component) doesn't exist yet."""
    path = path.absolute()
    if path.exists():
        return path.resolve()
    existing = path
    tail_parts = []
    while not existing.exists() and existing != existing.parent:
        tail_parts.append(existing.name)
        existing = existing.parent
    resolved_existing = existing.resolve()
    for part in reversed(tail_parts):
        resolved_existing = resolved_existing / part
    return resolved_existing
