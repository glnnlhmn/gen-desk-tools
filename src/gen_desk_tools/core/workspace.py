"""Path: src/gen_desk_tools/core/workspace.py

Workspace root discovery, POSIX path normalization, file discovery, and path routing.

Operational Role:
    Provides cross-platform path resolution primitives, canonical subsystem
    target mappings, and standardized timestamped report filename formatting
    shared across all GenDesk Tools subpackages so Windows and POSIX
    environments evaluate workspace boundaries, relative paths, out-of-root
    operational directories, exclusion-aware file discovery, and report output
    paths identically.

Functions:
    expand_path: Expand environment variables and user home (~) in a path string.
    resolve_workspace_root: Locate the canonical workspace root directory.
    resolve_operational_dir: Resolve a configured operational directory (in-root or absolute).
    to_posix_rel: Convert a workspace path into a normalized POSIX relative string.
    ensure_within_root: Resolve a path and verify it does not escape the workspace root.
    iter_workspace_files: Return sorted files under a path excluding cache/VCS dirs.
    build_report_filename: Format <program>[_<scope>][_<batch>]_YYYYMMDD_HHMMSS.<ext>.
    resolve_report_path: Resolve a report output path under the configured reports_dir.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any

__version__ = "1.1.0+build.4"

__all__ = [
    "MANDATORY_EXCLUSIONS",
    "MODE_TARGETS",
    "build_report_filename",
    "ensure_within_root",
    "expand_path",
    "iter_workspace_files",
    "resolve_operational_dir",
    "resolve_report_path",
    "resolve_workspace_root",
    "to_posix_rel",
]

ROOT_MARKERS: tuple[str, ...] = ("pyproject.toml", ".git")

# Canonical immutable mode -> (source relative path, matching tests relative path)
MODE_TARGETS: Mapping[str, tuple[str, str]] = MappingProxyType(
    {
        "src": ("src", "tests"),
    }
)

MANDATORY_EXCLUSIONS: frozenset[str] = frozenset(
    {
        ".git",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".venv",
        "__pycache__",
        "node_modules",
    }
)


def expand_path(raw: str | Path) -> Path:
    """Expand environment variables ($VAR / ${VAR} / %VAR%) and user home (~)."""
    return Path(os.path.expandvars(str(raw))).expanduser()


def resolve_workspace_root(
    cfg_root: str | Path | None = None,
    start_dir: Path | None = None,
) -> Path:
    """Resolve the canonical workspace root directory.

    Ignores empty strings and '.' in cfg_root so default config values trigger
    upward marker discovery (pyproject.toml or .git) from start_dir or cwd.

    Raises:
        FileNotFoundError: If an explicit cfg_root does not exist or is not a directory.
    """
    anchor = (start_dir or Path.cwd()).resolve()

    # --- Explicit Root Override ---
    if cfg_root is not None and str(cfg_root).strip() not in ("", "."):
        candidate = expand_path(cfg_root)
        resolved = (
            candidate.resolve() if candidate.is_absolute() else (anchor / candidate).resolve()
        )
        if not resolved.is_dir():
            raise FileNotFoundError(f"Configured workspace root does not exist: {resolved}")
        return resolved

    # --- Upward Marker Discovery ---
    for directory in (anchor, *anchor.parents):
        if any((directory / marker).exists() for marker in ROOT_MARKERS):
            return directory

    return anchor


def resolve_operational_dir(
    root: Path,
    cfg: Mapping[str, Any],
    key: str,
    default_rel: str,
    *,
    override_dir: Path | None = None,
    create_dir: bool = False,
) -> Path:
    """Resolve an operational directory (archive, download, gtemp, logs, reports).

    Absolute paths (e.g., C:/gen_desk_local/archive/gen-desk) are resolved
    directly outside the workspace root; relative paths are anchored to root.

    Raises:
        ValueError: If the configured 'workspace' section is not a mapping.
    """
    # Validate [workspace] upfront even when override_dir is set so bad config is never masked.
    workspace_section = cfg.get("workspace", {})
    if not isinstance(workspace_section, Mapping):
        raise ValueError("Config section 'workspace' must be a mapping.")

    if override_dir is not None:
        candidate = override_dir
    else:
        raw_entry = workspace_section.get(key, default_rel)
        # Fall back to default_rel on None or blank/whitespace strings instead of creating "None".
        raw_text = str(raw_entry).strip() if raw_entry is not None else ""
        candidate = expand_path(raw_text or default_rel)

    resolved = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
    if create_dir:
        resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def to_posix_rel(path: Path, root: Path) -> str:
    """Convert a workspace path into a normalized forward-slash relative string.

    Raises:
        ValueError: If path resolves outside root.
    """
    resolved_root = root.resolve()
    resolved_path = ensure_within_root(path, resolved_root)
    return resolved_path.relative_to(resolved_root).as_posix()


def ensure_within_root(path: Path, root: Path) -> Path:
    """Resolve path (anchoring relative paths to root) and enforce root containment.

    Raises:
        ValueError: If the resolved path escapes root.
    """
    resolved_root = root.resolve()
    candidate = path if path.is_absolute() else resolved_root / path
    resolved_path = candidate.resolve()

    if not resolved_path.is_relative_to(resolved_root):
        raise ValueError(f"Path escapes workspace root ({resolved_root}): {resolved_path}")

    return resolved_path


def _matches_workspace_file(
    item: Path,
    target: Path,
    suffixes: tuple[str, ...] | None,
    exclusions: frozenset[str],
) -> bool:
    """Return True if item is a non-excluded file matching suffixes."""
    if not item.is_file():
        return False
    if item != target and any(part in exclusions for part in item.relative_to(target).parts):
        return False
    return suffixes is None or item.suffix in suffixes


def iter_workspace_files(
    target: Path,
    *,
    suffixes: tuple[str, ...] | None = None,
    exclusions: frozenset[str] = MANDATORY_EXCLUSIONS,
) -> tuple[Path, ...]:
    """Return sorted files under target while filtering excluded directory names.

    Returns an empty tuple when target does not exist. When target is a single
    file, returns (target,) if it matches suffixes (or suffixes is None).
    """
    if not target.exists():
        return ()

    if target.is_file():
        return (target,) if _matches_workspace_file(target, target, suffixes, exclusions) else ()

    found = [
        item
        for item in target.rglob("*")
        if _matches_workspace_file(item, target, suffixes, exclusions)
    ]
    return tuple(sorted(found))


def build_report_filename(
    program: str,
    *,
    scope: str | None = None,
    batch: str | None = None,
    ext: str = "txt",
    timestamp: datetime | None = None,
) -> str:
    """Build a standardized timestamped report filename.

    Format: <program>[_<scope>][_<batch>]_YYYYMMDD_HHMMSS.<ext>
    """
    clean_prog = program.strip()
    if not clean_prog:
        raise ValueError("Report program name must not be empty.")

    stamp = (timestamp or datetime.now()).strftime("%Y%m%d_%H%M%S")
    parts = [clean_prog]
    if scope and scope.strip():
        parts.append(scope.strip())
    if batch and batch.strip():
        parts.append(batch.strip())
    parts.append(stamp)

    clean_ext = ext.lstrip(".") or "txt"
    return f"{'_'.join(parts)}.{clean_ext}"


def resolve_report_path(
    root: Path,
    cfg: Mapping[str, Any],
    filename: str,
    *,
    override_dir: Path | None = None,
    create_dir: bool = True,
) -> Path:
    """Resolve a report output path under the configured reports directory."""
    report_dir = resolve_operational_dir(
        root,
        cfg,
        "reports_dir",
        "reports",
        override_dir=override_dir,
        create_dir=create_dir,
    )
    return report_dir / filename
