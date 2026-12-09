"""Path: src/gen_desk_tools/menu/handlers.py

Interactive console input, in-process CLI dispatch, and Layer 2 submenus.

Operational Role:
    Implements crash-proof stdin reading, normalized in-process dispatch for
    Tier 1 GenDesk Tools CLIs, and all four Layer 2 submenus (Code Quality &
    Reports, File Intake & Docs, Backup Manager, and Configure Session Options).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from gen_desk_tools.backup_mgr import cli as backup_cli
from gen_desk_tools.core.cli import prompt_int_default
from gen_desk_tools.coverage_gaps import cli as gaps_cli
from gen_desk_tools.menu.session import (
    VALID_MODES,
    MenuSession,
    _on_off,
    _rebuild_logger,
    apply_project_switch,
)
from gen_desk_tools.metrics import cli as metrics_cli
from gen_desk_tools.radon_report import cli as radon_cli
from gen_desk_tools.readme_gen import cli as readme_cli
from gen_desk_tools.script_importer import cli as gsi_cli
from gen_desk_tools.structure import cli as structure_cli

__version__ = "1.1.0+build.1"

__all__ = [
    "_dispatch_cli",
    "_menu_backup",
    "_menu_configure",
    "_menu_intake_docs",
    "_menu_quality",
    "_safe_input",
    "_show_current_session",
]

# Single-flag Backup Manager actions dispatched directly without prompting.
_BACKUP_STATIC_FLAGS: dict[str, str] = {
    "1": "-s",
    "2": "-a",
    "4": "-p",
}


# --- Low-Level Input & In-Process Dispatch Helpers ---


def _is_strict_int(value: Any) -> bool:
    """Return True only for plain integers, excluding bool subclasses."""
    return isinstance(value, int) and not isinstance(value, bool)


def _safe_input(prompt: str) -> str | None:
    """Read a stripped line from stdin, returning None cleanly on EOF or Ctrl+C."""
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        print("")
        return None


def _dispatch_cli(
    tool_name: str,
    main_fn: Callable[[list[str] | None], Any],
    argv: list[str],
    logger: logging.Logger,
) -> int:
    """Invoke a GDT tool CLI main(argv) in-process, normalizing all exit paths.

    Guards against bool-as-int return values and catches SystemExit and
    unexpected exceptions so subcommand failures never crash the menu loop.
    """
    logger.debug("Dispatching %s with argv=%s", tool_name, argv)
    try:
        result = main_fn(argv)
        code = int(result) if _is_strict_int(result) else 0
        if code != 0:
            print(f"[ERROR] {tool_name} exited with status {code}.")
        return code
    except SystemExit as exc:
        if exc.code is None:
            return 0
        code = int(exc.code) if _is_strict_int(exc.code) else 1
        if code != 0:
            print(f"[ERROR] {tool_name} exited with status {code}.")
        return code
    except Exception as exc:
        logger.exception("Unhandled error while running %s", tool_name)
        print(f"[ERROR] {tool_name} failed: {exc}")
        return 1


def _prompt_target_path(
    prompt: str,
    session: MenuSession,
    *,
    require_exists: bool = False,
) -> str | None:
    """Prompt for a target file or folder path, optionally verifying it exists."""
    target = _safe_input(prompt)
    if not target:
        print("Cancelled.")
        return None
    if require_exists:
        candidate = Path(target)
        resolved = candidate if candidate.is_absolute() else (session.root / candidate)
        if not resolved.exists():
            print(f"[ERROR] Target path not found: {target}")
            return None
    return target


# --- Layer 2A: Code Quality & Reports Submenu ---


def _run_radon_action(
    session: MenuSession,
    logger: logging.Logger,
    *,
    hotspots_only: bool,
) -> None:
    """Dispatch gd-radon with standardized --scope and optional filters."""
    argv = [
        *session.common_argv(),
        "--scope",
        session.mode,
    ]
    if session.include_tests:
        argv.append("--include-tests")
    if hotspots_only:
        argv.extend(["-n", "C"])
    _dispatch_cli("gd-radon", radon_cli.main, argv, logger)


def _handle_radon_full(session: MenuSession, logger: logging.Logger) -> None:
    """Run the combined Radon CC/MI/RAW report."""
    _run_radon_action(session, logger, hotspots_only=False)


def _handle_radon_hotspots(session: MenuSession, logger: logging.Logger) -> None:
    """Run the Radon report filtered to Grade C+ hotspots."""
    _run_radon_action(session, logger, hotspots_only=True)


def _handle_structure_report(session: MenuSession, logger: logging.Logger) -> None:
    """Dispatch gd-struct using standardized --scope and --include-tests flags."""
    argv = [
        *session.common_argv(),
        "--scope",
        session.mode,
    ]
    if session.include_tests:
        argv.append("--include-tests")
    _dispatch_cli("gd-struct", structure_cli.main, argv, logger)


def _run_coverage_gaps_prompted(session: MenuSession, logger: logging.Logger) -> None:
    """Prompt for file path, start line, and line count (default 20), then run gd-gaps."""
    file_path = _safe_input("Target file path (blank to cancel): ")
    if not file_path:
        print("Cancelled.")
        return

    candidate = Path(file_path)
    resolved = candidate if candidate.is_absolute() else (session.root / candidate)
    if not resolved.is_file():
        print(f"[ERROR] File not found: {file_path}")
        return

    start = prompt_int_default("Start line", 1, minimum=1)
    count = prompt_int_default("Number of lines", 20, minimum=1)
    gap_spec = f"{start}-{start + count - 1}"
    argv = [
        *session.common_argv(),
        file_path,
        gap_spec,
    ]
    _dispatch_cli("gd-gaps", gaps_cli.main, argv, logger)


def _handle_metrics_pipeline(session: MenuSession, logger: logging.Logger) -> None:
    """Dispatch the full gd-metrics telemetry pipeline."""
    _dispatch_cli("gd-metrics", metrics_cli.main, [*session.common_argv()], logger)


_QUALITY_HANDLERS: dict[str, Callable[[MenuSession, logging.Logger], None]] = {
    "1": _handle_radon_full,
    "2": _handle_radon_hotspots,
    "3": _handle_structure_report,
    "4": _run_coverage_gaps_prompted,
    "5": _handle_metrics_pipeline,
}


def _menu_quality(session: MenuSession, logger: logging.Logger) -> None:
    """Layer 2A: Code Quality & Reports submenu (6 options)."""
    while True:
        print(f"\n--- Code Quality & Reports ({session.status_banner()}) ---")
        print("  1. Run Combined Radon Report (gd-radon)")
        print("  2. Run Radon Grade C+ Hotspots Only (gd-radon -n C)")
        print("  3. Run Directory Structure Report (gd-struct)")
        print("  4. Extract Coverage Gaps (gd-gaps)")
        print("  5. Run Full Metrics Pipeline (gd-metrics)")
        print("  0. Back")
        choice = _safe_input("Select [0-5]: ")
        if choice in (None, "0"):
            return
        handler = _QUALITY_HANDLERS.get(choice)
        if handler is None:
            print(f"[ERROR] Invalid selection: '{choice}'. Choose 0-5.")
            continue
        handler(session, logger)


# --- Layer 2B: File Intake & Documentation Submenu ---


def _run_gdrm_action(
    session: MenuSession,
    logger: logging.Logger,
    *,
    force_override: bool,
) -> None:
    """Dispatch gd-readme using --scope with automatic 'gd_tools' -> 'gdt' alias mapping."""
    target_alias = "gdt" if session.mode == "gd_tools" else session.mode
    argv = [*session.common_argv(), "--scope", target_alias]
    if force_override or session.force:
        argv.append("-f")
    _dispatch_cli("gd-readme", readme_cli.main, argv, logger)


def _menu_intake_docs(session: MenuSession, logger: logging.Logger) -> None:
    """Layer 2B: File Intake & Documentation submenu (5 options)."""
    while True:
        print(f"\n--- File Intake & Docs ({session.status_banner()}) ---")
        print("  1. Run Script Importer (gd-import / gsi)")
        print("  2. Run Script Importer + Clean Unparseable (gd-import --clean)")
        print("  3. Regenerate Package READMEs (gd-readme)")
        print("  4. Force Regenerate READMEs (gd-readme -f)")
        print("  0. Back")
        choice = _safe_input("Select [0-4]: ")
        if choice in (None, "0"):
            return
        if choice in ("1", "2"):
            argv = [*session.common_argv()]
            if choice == "2":
                argv.append("--clean")
            _dispatch_cli("gd-import", gsi_cli.main, argv, logger)
        elif choice in ("3", "4"):
            _run_gdrm_action(session, logger, force_override=(choice == "4"))
        else:
            print(f"[ERROR] Invalid selection: '{choice}'. Choose 0-4.")


# --- Layer 2C: Backup Manager Submenu ---


def _run_backup_target_prompted(session: MenuSession, logger: logging.Logger) -> None:
    """Prompt for an existing file or folder and dispatch gd-backup target backup."""
    target = _prompt_target_path(
        "File or folder to back up (blank to cancel): ",
        session,
        require_exists=True,
    )
    if target is not None:
        _dispatch_cli("gd-backup", backup_cli.main, [*session.common_argv(), target], logger)


def _run_backup_restore_prompted(session: MenuSession, logger: logging.Logger) -> None:
    """Prompt for a relative path and dispatch gd-backup single-file restore (-r)."""
    target = _prompt_target_path(
        "Relative path to restore (blank to cancel): ",
        session,
        require_exists=False,
    )
    if target is not None:
        _dispatch_cli(
            "gd-backup",
            backup_cli.main,
            [*session.common_argv(), "-r", target],
            logger,
        )


def _menu_backup(session: MenuSession, logger: logging.Logger) -> None:
    """Layer 2C: Backup Manager submenu (6 options)."""
    while True:
        print(f"\n--- Backup Manager (gd-backup) ({session.status_banner()}) ---")
        print("  1. Backup Status Audit (gd-backup -s)")
        print("  2. Auto-Backup Untracked Protected Files (gd-backup -a)")
        print("  3. Backup Specific File or Folder")
        print("  4. Prune Old Snapshots (gd-backup -p)")
        print("  5. Restore Single File (gd-backup -r)")
        print("  0. Back")
        choice = _safe_input("Select [0-5]: ")
        if choice in (None, "0"):
            return
        if choice in _BACKUP_STATIC_FLAGS:
            _dispatch_cli(
                "gd-backup",
                backup_cli.main,
                [*session.common_argv(), _BACKUP_STATIC_FLAGS[choice]],
                logger,
            )
        elif choice == "3":
            _run_backup_target_prompted(session, logger)
        elif choice == "5":
            _run_backup_restore_prompted(session, logger)
        else:
            print(f"[ERROR] Invalid selection: '{choice}'. Choose 0-5.")


# --- Layer 2D: Session Configuration Submenu ---


def _switch_session_project(
    session: MenuSession,
    cfg: dict[str, Any],
    logger: logging.Logger,
) -> tuple[dict[str, Any], logging.Logger]:
    """Prompt for a registered project name and reload root, config, mode, and logger."""
    current = session.project or "(none)"
    new_proj = _safe_input(f"Enter project name (e.g. gen-desk, gen-desk-tools) [{current}]: ")
    if not new_proj:
        return cfg, logger

    try:
        new_cfg, new_logger = apply_project_switch(session, new_proj)
    except Exception as exc:
        print(f"[ERROR] Failed to switch project to '{new_proj}': {exc}")
        return cfg, logger

    print(f"Switched project to '{new_proj}' ({session.root}).")
    return new_cfg, new_logger


def _prompt_mode_update(session: MenuSession) -> None:
    """Prompt the operator to update the active subsystem scope/mode."""
    print(f"Available modes: {', '.join(VALID_MODES)}")
    new_mode = _safe_input(f"Enter mode [{session.mode}]: ")
    if new_mode and new_mode in VALID_MODES:
        session.mode = new_mode
    elif new_mode:
        print(f"[ERROR] Invalid mode: '{new_mode}'.")


def _handle_config_mode(
    session: MenuSession,
    cfg: dict[str, Any],
    logger: logging.Logger,
) -> tuple[dict[str, Any], logging.Logger]:
    """Option 1: Update target subsystem mode."""
    _prompt_mode_update(session)
    return cfg, logger


def _handle_config_toggle_tests(
    session: MenuSession,
    cfg: dict[str, Any],
    logger: logging.Logger,
) -> tuple[dict[str, Any], logging.Logger]:
    """Option 2: Toggle include_tests flag."""
    session.include_tests = not session.include_tests
    return cfg, logger


def _handle_config_reports_dir(
    session: MenuSession,
    cfg: dict[str, Any],
    logger: logging.Logger,
) -> tuple[dict[str, Any], logging.Logger]:
    """Option 3: Prompt for a new reports output directory."""
    new_dir = _safe_input(f"Reports directory [{session.reports_dir}]: ")
    if new_dir:
        session.reports_dir = Path(new_dir)
    return cfg, logger


def _handle_config_toggle_verbose(
    session: MenuSession,
    cfg: dict[str, Any],
    logger: logging.Logger,
) -> tuple[dict[str, Any], logging.Logger]:
    """Option 4: Toggle verbose logging and rebuild the active logger."""
    session.verbose = not session.verbose
    return cfg, _rebuild_logger(session, cfg)


def _handle_config_toggle_debug(
    session: MenuSession,
    cfg: dict[str, Any],
    logger: logging.Logger,
) -> tuple[dict[str, Any], logging.Logger]:
    """Option 5: Toggle debug logging and rebuild the active logger."""
    session.debug = not session.debug
    return cfg, _rebuild_logger(session, cfg)


def _handle_config_toggle_force(
    session: MenuSession,
    cfg: dict[str, Any],
    logger: logging.Logger,
) -> tuple[dict[str, Any], logging.Logger]:
    """Option 6: Toggle force overwrite mode."""
    session.force = not session.force
    return cfg, logger


_CONFIG_HANDLERS: dict[
    str,
    Callable[
        [MenuSession, dict[str, Any], logging.Logger],
        tuple[dict[str, Any], logging.Logger],
    ],
] = {
    "1": _handle_config_mode,
    "2": _handle_config_toggle_tests,
    "3": _handle_config_reports_dir,
    "4": _handle_config_toggle_verbose,
    "5": _handle_config_toggle_debug,
    "6": _handle_config_toggle_force,
    "7": _switch_session_project,
}


def _print_configure_menu(session: MenuSession) -> None:
    """Display the 8-option Configure Session Options submenu."""
    proj_label = session.project or "(custom root)"
    print("\n--- Configure Session Options ---")
    print(f"  1. Target Mode [{session.mode}]")
    print(f"  2. Include Tests [{_on_off(session.include_tests)}]")
    print(f"  3. Reports Directory [{session.reports_dir}]")
    print(f"  4. Verbose Output [{_on_off(session.verbose)}]")
    print(f"  5. Debug Logging [{_on_off(session.debug)}]")
    print(f"  6. Force Mode [{_on_off(session.force)}]")
    print(f"  7. Target Project [{proj_label}]")
    print("  0. Back")


def _menu_configure(
    session: MenuSession,
    cfg: dict[str, Any],
    logger: logging.Logger,
) -> tuple[dict[str, Any], logging.Logger]:
    """Layer 2D: Configure Session Options submenu (8 options)."""
    while True:
        _print_configure_menu(session)
        choice = _safe_input("Select [0-7]: ")
        if choice in (None, "0"):
            return cfg, logger
        handler = _CONFIG_HANDLERS.get(choice)
        if handler is None:
            print(f"[ERROR] Invalid selection: '{choice}'. Choose 0-7.")
            continue
        cfg, logger = handler(session, cfg, logger)


# --- Layer 1 Informational Action ---


def _show_current_session(session: MenuSession, _logger: logging.Logger) -> None:
    """Print active project, workspace root, and formatted session banner."""
    print(f"Active Project: {session.project or '(custom root)'}")
    print(f"Workspace Root: {session.root}")
    print(f"Active Config: {session.status_banner()}")
