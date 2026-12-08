"""Path: src/gen_desk_tools/menu.py

Layered interactive console menu for GenDesk Tools (gd-menu).

Operational Role:
    Provides a standard-library, crash-proof, layered menu (at most 8 options
    per screen) allowing operators to configure session options once (active
    project, target mode, include tests, reports directory, verbose/debug
    logging, force mode) and invoke any GenDesk Tools utility in-process with
    consistent multi-project routing, --scope alignment, and logging.

Classes:
    MenuSession: Mutable session state shared across all menu actions.

Functions:
    build_parser: Construct the ArgumentParser for gd-menu.
    run_menu: Execute the interactive layered menu loop.
    main: Parse CLI arguments and launch the menu.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gen_desk_tools.backup_mgr import cli as backup_cli
from gen_desk_tools.core.cli import add_common_args, prompt_int_default
from gen_desk_tools.core.config import (
    DEFAULT_PROJECT_NAME,
    load_gdt_config,
    resolve_project_root,
)
from gen_desk_tools.core.logging import setup_tool_logger
from gen_desk_tools.core.workspace import MODE_TARGETS
from gen_desk_tools.coverage_gaps import cli as gaps_cli
from gen_desk_tools.metrics import cli as metrics_cli
from gen_desk_tools.radon_report import cli as radon_cli
from gen_desk_tools.readme_gen import cli as readme_cli
from gen_desk_tools.script_importer import cli as gsi_cli
from gen_desk_tools.structure import cli as structure_cli

__version__ = "1.0.2+build.1"

__all__ = [
    "MenuSession",
    "build_parser",
    "main",
    "run_menu",
]

# Valid target subsystem scopes/modes exposed in CLI choices and prompts.
VALID_MODES: tuple[str, ...] = tuple(sorted([*MODE_TARGETS, "all"]))

# Single-flag Backup Manager actions dispatched directly without prompting.
_BACKUP_STATIC_FLAGS: dict[str, str] = {
    "1": "-s",
    "2": "-a",
    "4": "-p",
}


# --- Session Model ---


@dataclass
class MenuSession:
    """Mutable session state inherited by every tool invoked from the menu.

    Attributes:
        root: Resolved workspace root directory for the active session.
        project: Active kebab-case project key from gen_desk_tools.toml, or None.
        explicit_root: Whether the session was launched with an explicit --root override.
        config_path: Optional explicit TOML configuration file override.
        mode: Active target subsystem scope/mode (e.g., 'gd_tools', 'gda', 'all').
        include_tests: Whether report tools include matching test directories.
        reports_dir: Relative or absolute destination directory for reports.
        verbose: Whether verbose console output is enabled.
        debug: Whether debug-level diagnostic logging is enabled.
        force: Whether force overwrite mode is propagated to supporting tools.
        prompts: Whether interactive confirmation prompts remain enabled.
    """

    root: Path
    project: str | None = None
    explicit_root: bool = False
    config_path: Path | None = None
    mode: str = "gd_tools"
    include_tests: bool = False
    reports_dir: Path = Path("reports")
    verbose: bool = False
    debug: bool = False
    force: bool = False
    prompts: bool = True

    def common_argv(self) -> list[str]:
        """Build common CLI flags propagating project/root, config, verbose, debug, and prompts.

        Emits --project when an active project is set without an explicit --root
        override, falling back to --root otherwise.
        """
        argv: list[str] = (
            ["--project", self.project]
            if (self.project and not self.explicit_root)
            else ["--root", str(self.root)]
        )
        if self.config_path is not None:
            argv.extend(["--config", str(self.config_path)])
        if self.verbose:
            argv.append("--verbose")
        if self.debug:
            argv.append("--debug")
        if self.prompts:
            argv.append("--prompts")
        return argv

    def status_banner(self) -> str:
        """Return a single-line pipe-delimited summary of active session settings."""
        proj_prefix = f"Project: {self.project} | " if self.project else ""
        return (
            f"{proj_prefix}Mode: {self.mode} | Tests: {_on_off(self.include_tests)} "
            f"| Reports: {self.reports_dir} | Verbose: {_on_off(self.verbose)} "
            f"| Debug: {_on_off(self.debug)}"
        )


# --- Low-Level Input, Logging & Dispatch Helpers ---


def _on_off(flag: bool) -> str:
    """Format a boolean toggle as 'ON' or 'OFF' for menu display."""
    return "ON" if flag else "OFF"


def _is_strict_int(value: Any) -> bool:
    """Return True only for plain integers, excluding bool subclasses."""
    return isinstance(value, int) and not isinstance(value, bool)


def _rebuild_logger(session: MenuSession, cfg: dict[str, Any]) -> logging.Logger:
    """Reconfigure the gd-menu logger using current session verbosity and debug flags."""
    return setup_tool_logger(
        "gd-menu",
        session.root,
        cfg,
        verbose=session.verbose,
        debug=session.debug,
    )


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
    """Dispatch gdradon with standardized --scope, reports directory, and optional filters."""
    argv = [
        *session.common_argv(),
        "--scope",
        session.mode,
        "--reports-dir",
        str(session.reports_dir),
    ]
    if session.include_tests:
        argv.append("-t")
    if hotspots_only:
        argv.extend(["-n", "C"])
    _dispatch_cli("gdradon", radon_cli.main, argv, logger)


def _handle_radon_full(session: MenuSession, logger: logging.Logger) -> None:
    """Run the combined Radon CC/MI/RAW report."""
    _run_radon_action(session, logger, hotspots_only=False)


def _handle_radon_hotspots(session: MenuSession, logger: logging.Logger) -> None:
    """Run the Radon report filtered to Grade C+ hotspots."""
    _run_radon_action(session, logger, hotspots_only=True)


def _handle_structure_report(session: MenuSession, logger: logging.Logger) -> None:
    """Dispatch gd-struct using standardized --scope and reports directory flags."""
    argv = [
        *session.common_argv(),
        "--scope",
        session.mode,
        "--reports-dir",
        str(session.reports_dir),
    ]
    if session.include_tests:
        argv.append("-t")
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
        "-o",
        str(session.reports_dir),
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
        print("  1. Run Combined Radon Report (gdradon)")
        print("  2. Run Radon Grade C+ Hotspots Only (gdradon -n C)")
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
    """Dispatch gdrm using --scope with automatic 'gd_tools' -> 'gdt' alias mapping."""
    target_alias = "gdt" if session.mode == "gd_tools" else session.mode
    argv = [*session.common_argv(), "--scope", target_alias]
    if force_override or session.force:
        argv.append("-f")
    _dispatch_cli("gdrm", readme_cli.main, argv, logger)


def _menu_intake_docs(session: MenuSession, logger: logging.Logger) -> None:
    """Layer 2B: File Intake & Documentation submenu (5 options)."""
    while True:
        print(f"\n--- File Intake & Docs ({session.status_banner()}) ---")
        print("  1. Run Script Importer (gsi)")
        print("  2. Run Script Importer + Clean Unparseable (gsi --clean)")
        print("  3. Regenerate Package READMEs (gdrm)")
        print("  4. Force Regenerate READMEs (gdrm -f)")
        print("  0. Back")
        choice = _safe_input("Select [0-4]: ")
        if choice in (None, "0"):
            return
        if choice in ("1", "2"):
            argv = [*session.common_argv()]
            if choice == "2":
                argv.append("--clean")
            _dispatch_cli("gsi", gsi_cli.main, argv, logger)
        elif choice in ("3", "4"):
            _run_gdrm_action(session, logger, force_override=(choice == "4"))
        else:
            print(f"[ERROR] Invalid selection: '{choice}'. Choose 0-4.")


# --- Layer 2C: Backup Manager Submenu ---


def _run_backup_target_prompted(session: MenuSession, logger: logging.Logger) -> None:
    """Prompt for an existing file or folder and dispatch gdb target backup."""
    target = _prompt_target_path(
        "File or folder to back up (blank to cancel): ",
        session,
        require_exists=True,
    )
    if target is not None:
        _dispatch_cli("gdb", backup_cli.main, [*session.common_argv(), target], logger)


def _run_backup_restore_prompted(session: MenuSession, logger: logging.Logger) -> None:
    """Prompt for a relative path and dispatch gdb single-file restore (-r)."""
    target = _prompt_target_path(
        "Relative path to restore (blank to cancel): ",
        session,
        require_exists=False,
    )
    if target is not None:
        _dispatch_cli("gdb", backup_cli.main, [*session.common_argv(), "-r", target], logger)


def _menu_backup(session: MenuSession, logger: logging.Logger) -> None:
    """Layer 2C: Backup Manager submenu (6 options)."""
    while True:
        print(f"\n--- Backup Manager (gdb) ({session.status_banner()}) ---")
        print("  1. Backup Status Audit (gdb -s)")
        print("  2. Auto-Backup Untracked Protected Files (gdb -a)")
        print("  3. Backup Specific File or Folder")
        print("  4. Prune Old Snapshots (gdb -p)")
        print("  5. Restore Single File (gdb -r)")
        print("  0. Back")
        choice = _safe_input("Select [0-5]: ")
        if choice in (None, "0"):
            return
        if choice in _BACKUP_STATIC_FLAGS:
            _dispatch_cli(
                "gdb",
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
        new_root = resolve_project_root(
            root_dir=None,
            project=new_proj,
            config_path=session.config_path,
        )
        new_cfg = load_gdt_config(
            root_dir=new_root,
            config_path=session.config_path,
            project=new_proj,
        )
    except Exception as exc:
        print(f"[ERROR] Failed to switch project to '{new_proj}': {exc}")
        return cfg, logger

    session.project = new_proj
    session.root = new_root
    session.explicit_root = False
    session.mode = str(new_cfg.get("default_mode", session.mode))
    session.reports_dir = Path(str(new_cfg.get("workspace", {}).get("reports_dir", "reports")))
    new_logger = _rebuild_logger(session, new_cfg)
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


# --- Layer 1 Main Menu & CLI Entrypoint ---


def _show_current_session(session: MenuSession, _logger: logging.Logger) -> None:
    """Print active project, workspace root, and formatted session banner."""
    print(f"Active Project: {session.project or '(custom root)'}")
    print(f"Workspace Root: {session.root}")
    print(f"Active Config: {session.status_banner()}")


_MAIN_MENU_HANDLERS: dict[str, Callable[[MenuSession, logging.Logger], None]] = {
    "1": _menu_quality,
    "2": _menu_intake_docs,
    "3": _menu_backup,
    "5": _show_current_session,
}


def _print_main_menu(session: MenuSession) -> None:
    """Display the Layer 1 GenDesk Tools main menu."""
    print(f"\n=== GenDesk Tools ({session.status_banner()}) ===")
    print("  1. Code Quality & Reports")
    print("  2. File Intake & Docs")
    print("  3. Backup Manager (gdb)")
    print("  4. Configure Session Options")
    print("  5. Show Current Session")
    print("  0. Exit")


def _validate_root_project_pair(
    root: Path,
    root_arg: Path | None,
    project_arg: str | None,
    config_path: Path | None,
) -> None:
    """Raise ValueError when --root and --project point to conflicting roots."""
    if root_arg is None or project_arg is None:
        return
    project_root = resolve_project_root(
        root_dir=None,
        project=project_arg,
        config_path=config_path,
    )
    if root.resolve() != project_root.resolve():
        raise ValueError(
            f"Conflicting --root ({root.resolve()}) and --project '{project_arg}' "
            f"(expected root {project_root.resolve()})."
        )


def _init_session(
    args: argparse.Namespace,
) -> tuple[MenuSession, dict[str, Any], logging.Logger] | None:
    """Resolve project root, load TOML config, and construct the initial session."""
    try:
        root = resolve_project_root(
            root_dir=args.root,
            project=args.project,
            config_path=args.config,
        )
        _validate_root_project_pair(root, args.root, args.project, args.config)
        cfg = load_gdt_config(root_dir=root, config_path=args.config, project=args.project)
    except Exception as exc:
        print(f"[ERROR] Failed to load GDT configuration: {exc}")
        return None

    active_project = (
        args.project.strip()
        if isinstance(args.project, str) and args.project.strip()
        else str(cfg.get("project") or DEFAULT_PROJECT_NAME)
    )
    reports_dir = (
        args.reports_dir
        if args.reports_dir is not None
        else Path(str(cfg.get("workspace", {}).get("reports_dir", "reports")))
    )
    mode = str(args.mode) if args.mode else str(cfg.get("default_mode", "gd_tools"))
    session = MenuSession(
        root=root,
        project=active_project,
        explicit_root=(args.root is not None),
        config_path=args.config,
        mode=mode,
        reports_dir=reports_dir,
        verbose=bool(args.verbose),
        debug=bool(args.debug),
        prompts=True,
    )
    logger = _rebuild_logger(session, cfg)
    return session, cfg, logger


def build_parser() -> argparse.ArgumentParser:
    """Construct and return the ArgumentParser for gd-menu.

    Returns:
        Configured ArgumentParser with shared GDT flags, -m/--mode/--scope,
        and --reports-dir.
    """
    parser = argparse.ArgumentParser(
        prog="gd-menu",
        description="GenDesk Tools Interactive Menu (gd-menu)",
    )
    add_common_args(parser)
    parser.add_argument(
        "-m",
        "--mode",
        "--scope",
        dest="mode",
        type=str,
        default=None,
        choices=list(VALID_MODES),
        help="Initial target subsystem scope/mode (defaults to project default_mode or gd_tools).",
    )
    parser.add_argument(
        "--reports-dir",
        type=Path,
        default=None,
        help="Initial reports directory override.",
    )
    return parser


def run_menu(args: argparse.Namespace) -> int:
    """Initialize session state, configure logging, and run the layered menu loop.

    Args:
        args: Parsed CLI arguments from build_parser().

    Returns:
        POSIX exit code (0 on normal exit, 1 if initial configuration fails).
    """
    init_result = _init_session(args)
    if init_result is None:
        return 1
    session, cfg, logger = init_result

    while True:
        _print_main_menu(session)
        choice = _safe_input("Select [0-5]: ")
        if choice in (None, "0"):
            print("Exiting GenDesk Tools.")
            return 0
        if choice == "4":
            cfg, logger = _menu_configure(session, cfg, logger)
            continue
        handler = _MAIN_MENU_HANDLERS.get(choice)
        if handler is None:
            print(f"[ERROR] Invalid selection: '{choice}'. Choose 0-5.")
            continue
        handler(session, logger)


def main(argv: list[str] | None = None) -> None:
    """Parse CLI arguments, launch the interactive menu, and exit cleanly.

    Args:
        argv: Optional argument list; defaults to sys.argv[1:] when None.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    sys.exit(run_menu(args))
