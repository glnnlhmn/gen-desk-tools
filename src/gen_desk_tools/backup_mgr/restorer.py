"""Path: src/gen_desk_tools/backup_mgr/restorer.py

Single-file and batch restoration engine for GenDesk Backup Manager (gd-backup).

Operational Role:
    Parses line-delimited restore manifests, verifies protected-domain
    authorization, discovers the newest archive Safe Backup snapshot (.bk)
    with Git HEAD fallback via gen_desk_tools.core.process.run_command, and
    atomically restores files via gen_desk_tools.core.backup.atomic_copy.

Classes:
    BackupCandidate: Immutable path and timestamp pair for a discovered snapshot.

Functions:
    parse_restore_list: Parse a plain-text manifest of relative target paths.
    find_latest_archive_backup: Locate the newest .bk snapshot for a target file.
    restore_from_git: Attempt fallback restoration from Git HEAD.
    restore_file_entry: Restore a single protected-domain file from archive or Git.
    restore_batch_from_list: Restore all targets listed in a manifest file.
"""

from __future__ import annotations

import logging
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, NamedTuple

from gen_desk_tools.backup_mgr.engine import parse_backup_filename
from gen_desk_tools.core.backup import atomic_copy, is_protected_domain
from gen_desk_tools.core.process import run_command
from gen_desk_tools.core.workspace import resolve_operational_dir, to_posix_rel

__version__ = "1.1.0+build.1"

__all__ = [
    "BackupCandidate",
    "find_latest_archive_backup",
    "parse_restore_list",
    "restore_batch_from_list",
    "restore_file_entry",
    "restore_from_git",
]


class BackupCandidate(NamedTuple):
    """Encapsulates discovered backup candidate metadata.

    Attributes:
        path: Full path to the candidate ``.bk`` snapshot file.
        timestamp: Parsed snapshot timestamp (or file mtime fallback).
    """

    path: Path
    timestamp: datetime


def _log_result(
    ok: bool,
    msg: str,
    logger: logging.Logger | None,
    level: int,
) -> tuple[bool, str]:
    """Emit a log message when logger is active and return (ok, msg)."""
    if logger is not None:
        logger.log(level, msg)
    return ok, msg


def parse_restore_list(manifest_path: Path) -> list[str]:
    """Parse a text file containing line-delimited relative target paths.

    Blank lines and ``#``-prefixed comments are ignored; Windows backslashes
    are normalized to forward slashes.

    Args:
        manifest_path: Path to the plain-text restore manifest file.

    Returns:
        List of normalized POSIX relative paths (empty if manifest is missing).
    """
    if not manifest_path.is_file():
        return []

    targets: list[str] = []
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        cleaned = line.strip()
        if cleaned and not cleaned.startswith("#"):
            targets.append(cleaned.replace("\\", "/"))
    return targets


def find_latest_archive_backup(
    target_rel_path: str,
    archive_root: Path,
) -> BackupCandidate | None:
    """Search archive_root for the newest Safe Backup matching target_rel_path's filename.

    Args:
        target_rel_path: Workspace-relative path of the file being restored.
        archive_root: Root directory of the Safe Backup archive store.

    Returns:
        Newest ``BackupCandidate`` by ``(timestamp, filename)``, or None if not found.
    """
    if not archive_root.is_dir():
        return None

    target_name = Path(target_rel_path).name
    candidates: list[BackupCandidate] = []
    for bk_file in archive_root.rglob("*.bk"):
        if not bk_file.is_file():
            continue
        orig_name, ts = parse_backup_filename(bk_file.name)
        if orig_name == target_name:
            # Fall back to filesystem mtime when a snapshot lacks a parsed timestamp.
            if ts is None:
                ts = datetime.fromtimestamp(bk_file.stat().st_mtime)
            candidates.append(BackupCandidate(path=bk_file, timestamp=ts))

    if not candidates:
        return None

    # Sort descending by timestamp then filename for deterministic tie-breaking.
    candidates.sort(key=lambda c: (c.timestamp, c.path.name), reverse=True)
    return candidates[0]


def restore_from_git(target_path: Path, root_dir: Path) -> bool:
    """Attempt to restore target_path directly from Git HEAD.

    Args:
        target_path: Workspace-relative path passed to ``git checkout HEAD --``.
        root_dir: Git repository root directory used as subprocess ``cwd``.

    Returns:
        True when ``git checkout`` exits cleanly with code 0, False otherwise.
    """
    res = run_command(
        ["git", "checkout", "HEAD", "--", str(target_path)],
        cwd=root_dir,
        runner=subprocess.run,
    )
    return res.ok


def restore_file_entry(
    rel_path: str,
    root_dir: Path,
    cfg: dict[str, Any],
    *,
    logger: logging.Logger | None = None,
) -> tuple[bool, str]:
    """Restore a single protected-domain file from its newest archive backup or Git HEAD.

    Rejects targets outside ``root_dir`` or outside configured protected code
    domains before attempting archive copy or Git HEAD fallback.

    Args:
        rel_path: Relative path of the target file to restore.
        root_dir: Resolved workspace root directory.
        cfg: Merged GenDesk Tools configuration dictionary.
        logger: Optional logger for recording restore outcomes.

    Returns:
        Tuple of ``(succeeded, status_message)``.
    """
    target = (root_dir / Path(rel_path)).resolve()
    try:
        posix_rel = to_posix_rel(target, root_dir)
    except ValueError:
        return _log_result(
            False,
            f"REJECTED (outside workspace root): {rel_path}",
            logger,
            logging.WARNING,
        )

    # Enforce protected-domain boundary so arbitrary non-code files are never overwritten.
    if not is_protected_domain(target, root_dir, cfg):
        return _log_result(
            False,
            f"REJECTED (outside protected code domains): {posix_rel}",
            logger,
            logging.WARNING,
        )

    # Prefer the newest Safe Backup archive snapshot over Git HEAD.
    archive_root = resolve_operational_dir(root_dir, cfg, "archive_dir", "archive")
    candidate = find_latest_archive_backup(posix_rel, archive_root)
    if candidate is not None:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            atomic_copy(candidate.path, target)
        except OSError as exc:
            return _log_result(
                False,
                f"FAILED (I/O error restoring archive backup): {posix_rel}: {exc}",
                logger,
                logging.ERROR,
            )
        return _log_result(
            True,
            f"RESTORED (archive): {posix_rel} <- {candidate.path.name}",
            logger,
            logging.INFO,
        )

    # Fall back to Git HEAD when no archive snapshot exists.
    if restore_from_git(Path(posix_rel), root_dir):
        return _log_result(
            True,
            f"RESTORED (git HEAD): {posix_rel}",
            logger,
            logging.INFO,
        )

    return _log_result(
        False,
        f"FAILED (no archive backup or git HEAD entry): {posix_rel}",
        logger,
        logging.ERROR,
    )


def restore_batch_from_list(
    manifest_path: Path,
    root_dir: Path,
    cfg: dict[str, Any],
    *,
    logger: logging.Logger | None = None,
) -> tuple[int, int, list[str]]:
    """Restore all files listed in manifest_path and return (succeeded, failed, messages).

    Args:
        manifest_path: Path to the line-delimited restore manifest.
        root_dir: Resolved workspace root directory.
        cfg: Merged GenDesk Tools configuration dictionary.
        logger: Optional logger passed through to ``restore_file_entry()``.

    Returns:
        Tuple of ``(succeeded_count, failed_count, status_messages)``.
    """
    targets = parse_restore_list(manifest_path)
    succeeded = 0
    failed = 0
    messages: list[str] = []

    for rel_path in targets:
        ok, msg = restore_file_entry(rel_path, root_dir, cfg, logger=logger)
        messages.append(msg)
        if ok:
            succeeded += 1
        else:
            failed += 1

    return succeeded, failed, messages
