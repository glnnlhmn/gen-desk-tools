"""Path: src/gen_desk_tools/backup_mgr/cli.py

Command-line interface entrypoint for GenDesk Backup Manager (gd-backup).

Operational Role:
    Registers shared gen_desk_tools.core CLI flags and mutating safety flags
    (-f/--force, --no-prompts) alongside target backup, -a/--auto, -s/--status
    (4-section audit), -p/--prune, -r/--restore, -R/--restore-list, and
    --no-recursive, dispatching each requested action to backup_mgr engines.

Functions:
    build_parser: Construct the ArgumentParser for gd-backup.
    run: Execute parsed gd-backup actions and return a POSIX exit code.
    main: Parse CLI arguments and exit with run()'s status code.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import Any

from gen_desk_tools.backup_mgr.auditor import audit_workspace, format_full_audit_report
from gen_desk_tools.backup_mgr.engine import (
    backup_folder,
    create_single_backup,
    run_auto_backup,
)
from gen_desk_tools.backup_mgr.pruner import execute_prune
from gen_desk_tools.backup_mgr.restorer import restore_batch_from_list, restore_file_entry
from gen_desk_tools.core.cli import add_common_args, add_safety_args
from gen_desk_tools.core.config import load_gdt_config, resolve_project_root
from gen_desk_tools.core.logging import setup_tool_logger
from gen_desk_tools.core.workspace import resolve_operational_dir

__version__ = "1.1.0+build.1"

__all__ = [
    "build_parser",
    "main",
    "run",
]


def build_parser() -> argparse.ArgumentParser:
    """Construct and return the ArgumentParser for gd-backup.

    Registers universal GDT flags, mutating safety flags (-f/--force,
    --no-prompts), and backup/audit/prune/restore sub-action flags.

    Returns:
        Configured ArgumentParser instance for ``gd-backup``.
    """
    parser = argparse.ArgumentParser(
        prog="gd-backup",
        description=(
            "GenDesk Backup Manager (gd-backup) - Safe Backups, Status Audits, Pruning & Restore."
        ),
    )
    add_common_args(parser)
    add_safety_args(parser)
    parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help="Target file or directory to back up (also filters -s/--status output).",
    )
    parser.add_argument(
        "-a",
        "--auto",
        action="store_true",
        help="Back up all protected-domain files currently lacking an archive snapshot.",
    )
    parser.add_argument(
        "-s",
        "--status",
        action="store_true",
        help="Print 4-section status report (BACKUP NEWER, NO BACKUP, BACK OKAY, NO ORIGIN).",
    )
    parser.add_argument(
        "-p",
        "--prune",
        action="store_true",
        help="Prune old archive snapshots exceeding configured retention limits.",
    )
    parser.add_argument(
        "-r",
        "--restore",
        type=str,
        default=None,
        help="Restore a single protected file from its newest archive snapshot or Git HEAD.",
    )
    parser.add_argument(
        "-R",
        "--restore-list",
        type=Path,
        default=None,
        help="Batch-restore relative file paths listed in a plain-text manifest file.",
    )
    parser.add_argument(
        "--no-recursive",
        action="store_true",
        help="For directory targets, back up immediate files only (non-recursive).",
    )
    return parser


def _echo(message: str, *, quiet: bool) -> None:
    """Print message to stdout unless quiet mode is active."""
    if not quiet:
        print(message)


def _handle_single_restore(
    restore_target: str,
    root: Path,
    cfg: dict[str, Any],
    logger: logging.Logger,
    *,
    quiet: bool,
) -> int:
    """Execute single-file restoration and return a POSIX exit code.

    Args:
        restore_target: Relative or workspace path of the file to restore.
        root: Resolved workspace root directory.
        cfg: Merged GenDesk Tools configuration dictionary.
        logger: Active ``gd-backup`` logger instance.
        quiet: Suppress non-error stdout messages when True.

    Returns:
        0 on successful restoration, 1 on rejection or I/O failure.
    """
    ok, msg = restore_file_entry(restore_target, root, cfg, logger=logger)
    if not ok:
        print(msg, file=sys.stderr)
        return 1
    _echo(msg, quiet=quiet)
    return 0


def _handle_restore_list(
    restore_list: Path,
    root: Path,
    cfg: dict[str, Any],
    logger: logging.Logger,
    *,
    quiet: bool = False,
) -> int:
    """Execute batch restoration from a manifest file and return a POSIX exit code.

    Args:
        restore_list: Path to a line-delimited manifest of relative file paths.
        root: Resolved workspace root directory.
        cfg: Merged GenDesk Tools configuration dictionary.
        logger: Active ``gd-backup`` logger instance.
        quiet: Suppress per-entry stdout summaries when True.

    Returns:
        0 if every manifest entry restored cleanly, 1 if the manifest is missing
        or any entry failed.
    """
    # Anchor relative manifest paths to the active workspace root.
    manifest = restore_list if restore_list.is_absolute() else (root / restore_list)
    if not manifest.is_file():
        print(f"Error: Restore manifest not found: {restore_list}", file=sys.stderr)
        return 1
    succ, fail, msgs = restore_batch_from_list(manifest, root, cfg, logger=logger)
    if not quiet:
        for msg in msgs:
            print(f"  {msg}")
        print(f"Restoration completed: {succ} restored, {fail} failed.")
    return 1 if fail > 0 else 0


def _handle_target_backup(
    target_arg: str,
    root: Path,
    cfg: dict[str, Any],
    logger: logging.Logger,
    *,
    no_recursive: bool,
    quiet: bool = False,
) -> int:
    """Back up a single file or directory target and return a POSIX exit code.

    Args:
        target_arg: File or folder path supplied on the command line.
        root: Resolved workspace root directory.
        cfg: Merged GenDesk Tools configuration dictionary.
        logger: Active ``gd-backup`` logger instance.
        no_recursive: Limit folder backups to immediate children when True.
        quiet: Suppress non-error stdout messages when True.

    Returns:
        0 on success, 1 if the target does not exist or is outside protected domains.
    """
    target_path = Path(target_arg)
    resolved_target = target_path if target_path.is_absolute() else (root / target_path)
    if resolved_target.is_dir():
        created = backup_folder(
            resolved_target, root, cfg, recursive=not no_recursive, logger=logger
        )
        _echo(f"Folder backup completed: {len(created)} snapshots created.", quiet=quiet)
        return 0
    if resolved_target.is_file():
        bk = create_single_backup(resolved_target, root, cfg, logger=logger)
        if bk is None:
            _echo(f"Skipped (outside protected domains): {target_arg}", quiet=quiet)
            return 1
        # Display root-relative POSIX path when archive lives inside the workspace.
        display = bk.relative_to(root).as_posix() if bk.is_relative_to(root) else bk.as_posix()
        _echo(f"Backup created: {display}", quiet=quiet)
        return 0

    print(f"Error: Target not found: {target_arg}", file=sys.stderr)
    return 1


def _dispatch_flag_actions(
    args: argparse.Namespace,
    root: Path,
    cfg: dict[str, Any],
    logger: logging.Logger,
) -> tuple[int, int]:
    """Execute flag actions (-s, -a, -r, -R, -p) and return (actions_run, exit_code).

    Args:
        args: Parsed CLI namespace from ``build_parser()``.
        root: Resolved workspace root directory.
        cfg: Merged GenDesk Tools configuration dictionary.
        logger: Active ``gd-backup`` logger instance.

    Returns:
        Tuple of ``(actions_executed, exit_code)``; short-circuits with exit
        code 1 if a restore action fails.
    """
    actions_executed = 0
    quiet = bool(args.quiet)

    # --- Status Audit & Automated Domain Scan ---
    if args.status:
        actions_executed += 1
        partitioned = audit_workspace(root, cfg, target_rel_path=args.target)
        _echo(format_full_audit_report(partitioned), quiet=quiet)

    if args.auto:
        actions_executed += 1
        results = run_auto_backup(root, cfg, logger=logger)
        _echo(f"Auto-backup completed: {len(results)} files processed.", quiet=quiet)

    # --- Single-File & Manifest Restoration ---
    if args.restore:
        actions_executed += 1
        if _handle_single_restore(args.restore, root, cfg, logger, quiet=quiet) != 0:
            return actions_executed, 1

    if args.restore_list:
        actions_executed += 1
        if _handle_restore_list(args.restore_list, root, cfg, logger, quiet=quiet) != 0:
            return actions_executed, 1

    # --- Retention Pruning ---
    if args.prune:
        actions_executed += 1
        archive_root = resolve_operational_dir(root, cfg, "archive_dir", "archive")
        pruned = execute_prune(archive_root, cfg, logger=logger)
        _echo(f"Prune completed: {len(pruned)} snapshots removed.", quiet=quiet)

    return actions_executed, 0


def run(args: argparse.Namespace) -> int:
    """Execute the requested gd-backup operations and return a POSIX exit code.

    Resolves the target project root and GDT configuration, configures tool
    logging, dispatches any flag actions, and falls back to positional target
    backup when ``--status`` did not consume ``args.target``.

    Args:
        args: Parsed CLI arguments from ``build_parser()``.

    Returns:
        POSIX exit code (0 on success, 1 on configuration or action failure).
    """
    try:
        root = resolve_project_root(
            root_dir=args.root,
            project=args.project,
            config_path=args.config,
        )
        cfg = load_gdt_config(root_dir=root, config_path=args.config, project=args.project)
    except Exception as exc:
        print(f"[ERROR] Failed to load GDT configuration: {exc}", file=sys.stderr)
        return 1

    logger = setup_tool_logger(
        "gd-backup",
        root,
        cfg,
        verbose=args.verbose,
        debug=args.debug,
        quiet=args.quiet,
    )
    actions_executed, exit_code = _dispatch_flag_actions(args, root, cfg, logger)
    if exit_code != 0:
        return exit_code

    # --- Positional Target Backup (when not consumed as --status filter) ---
    if args.target and not args.status:
        actions_executed += 1
        return _handle_target_backup(
            args.target,
            root,
            cfg,
            logger,
            no_recursive=args.no_recursive,
            quiet=bool(args.quiet),
        )

    if actions_executed == 0:
        print("No action specified. Run 'gd-backup --help' for usage.", file=sys.stderr)
        return 1

    return 0


def main(argv: list[str] | None = None) -> None:
    """Parse CLI arguments, execute gd-backup, and exit with its status code.

    Args:
        argv: Optional argument list; defaults to ``sys.argv[1:]`` when None.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    sys.exit(run(args))
