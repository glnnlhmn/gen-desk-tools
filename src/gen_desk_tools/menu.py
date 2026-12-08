"""Path: src/gen_desk_tools/menu.py

Layered interactive console menu for GenDesk Tools (gd-menu).

Operational Role:
    Provides a standard-library, crash-proof, layered menu (at most 8 options
    per screen) allowing operators to configure session options once (active
    project, target mode, include tests, reports directory, verbose/debug
    logging, force mode) and invoke any GenDesk Tools utility in-process with
    consistent multi-project routing, logging, and debug flag propagation.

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
from gen_desk_tools.core.config import load_gdt_config, resolve_project_root
from gen_desk_tools.core.logging import setup_tool_logger
from gen_desk_tools.core.workspace import MODE_TARGETS
from gen_desk_tools.coverage_gaps import cli as gaps_cli
from gen_desk_tools.metrics import cli as metrics_cli
from gen_desk_tools.radon_report import cli as radon_cli
from gen_desk_tools.readme_gen import cli as readme_cli
from gen_desk_tools.script_importer import cli as gsi_cli
from gen_desk_tools.structure import cli as structure_cli

__version__ = "1.0.1+build.3"

__all__ = [
    "MenuSession",
    "build_parser",
    "main",
    "run_menu",
]

# Valid target subsystem modes exposed in CLI choices and interactive prompts.
VALID_MODES: tuple[str, ...] = tuple(sorted([*MODE_TARGETS, "all"]))

# Maps canonical GDT mode names to gd-struct's dedicated subsystem CLI flags.
_STRUCT_MODE_FLAGS: dict[str, str] = {
    "gda": "--gd",
    "gen_desk": "--gen-desk",
    "gd_tools": "--gd-tools",
    "system": "--system",
    "cli": "--cli",
    "src": "--src",
    "all": "--all",
}


@dataclass
class MenuSession:
    """Mutable session state inherited by every tool invoked from the menu.

    Attributes:
        root: Resolved workspace root directory for the active session.
        project: Active kebab-case project key from gen_desk_tools.toml, or None.
        config_path: Optional explicit TOML configuration file override.
        mode: Active target subsystem mode (e.g., 'gd_tools', 'gda', 'all').
        include_tests: Whether report tools include matching test directories.
        reports_dir: Relative or absolute destination directory for reports.
        verbose: Whether verbose console output is enabled.
        debug: Whether debug-level diagnostic logging is enabled.
        force: Whether force overwrite mode is propagated to supporting tools.
        prompts: Whether interactive confirmation prompts remain enabled.
    """

    root: Path
    project: str | None = None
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

        Emits --project when an active project is set (avoiding conflicting --root + --project
        combinations in downstream CLIs), falling back to --root otherwise.

        Returns:
            List of CLI argument tokens ready to prepend to any GDT subcommand.
        """
        argv: list[str] = (
            ["--project", self.project] if self.project else ["--root", str(self.root)]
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
        """Return a single-line summary of active session configuration.

        Returns:
            Pipe-delimited status banner displayed in every menu header.
        """
        proj_prefix = f"Project: {self.project} | " if self.project else ""
        tests_str = "ON" if self.include_tests else "OFF"
        dbg_str = "ON" if self.debug else "OFF"
        verb_str = "ON" if self.verbose else "OFF"
        return (
            f"{proj_prefix}Mode: {self.mode} | Tests: {tests_str} | Reports: {self.reports_dir} "
            f"| Verbose: {verb_str} | Debug: {dbg_str}"
        )


def _safe_input(prompt: str) -> str | None:
    """Read a line from stdin, returning None cleanly on EOF or Ctrl+C.

    Args:
        prompt: Prompt text displayed to the operator.

    Returns:
        Stripped user input string, or None when stdin closes or is interrupted.
    """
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
    """Invoke a GDT tool CLI main(argv) in-process, catching all errors cleanly.

    Normalizes integer returns, SystemExit codes, and unexpected exceptions so
    a failing subcommand never crashes the interactive menu loop.

    Args:
        tool_name: Human-readable CLI command name for diagnostics.
        main_fn: Target tool's main(argv) callable.
        argv: Pre-built argument list forwarded to main_fn.
        logger: Active gd-menu logger for debug and exception traces.

    Returns:
        Normalized POSIX exit code (0 on success, non-zero on failure).
    """
    logger.debug("Dispatching %s with argv=%s", tool_name, argv)
    try:
        result = main_fn(argv)
        code = int(result) if isinstance(result, int) else 0
        if code != 0:
            print(f"[ERROR] {tool_name} exited with status {code}.")
        return code
    except SystemExit as exc:
        if exc.code is None:
            return 0
        code = int(exc.code) if isinstance(exc.code, int) else 1
        if code != 0:
            print(f"[ERROR] {tool_name} exited with status {code}.")
        return code
    except Exception as exc:
        logger.exception("Unhandled error while running %s", tool_name)
        print(f"[ERROR] {tool_name} failed: {exc}")
        return 1


def _run_coverage_gaps_prompted(session: MenuSession, logger: logging.Logger) -> None:
    """Prompt for file path, start line, and line count (default 20), then run gd-gaps.

    Validates that the target file exists relative to session.root (or as an
    absolute path) before invoking gd-gaps.

    Args:
        session: Active MenuSession supplying root, reports_dir, and common flags.
        logger: Active gd-menu logger.
    """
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


def _menu_quality(session: MenuSession, logger: logging.Logger) -> None:
    """Layer 2A: Code Quality & Reports submenu (6 options).

    Dispatches gdradon, gd-struct, gd-gaps, and gd-metrics using the active
    session's project/root, mode, include_tests, and reports_dir settings.

    Args:
        session: Active MenuSession.
        logger: Active gd-menu logger.
    """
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
        # Dispatch Radon, Structure, Coverage Gaps, or full Metrics pipeline.
        if choice in ("1", "2"):
            argv = [
                *session.common_argv(),
                "-m",
                session.mode,
                "--reports-dir",
                str(session.reports_dir),
            ]
            if session.include_tests:
                argv.append("-t")
            if choice == "2":
                argv.extend(["-n", "C"])
            _dispatch_cli("gdradon", radon_cli.main, argv, logger)
        elif choice == "3":
            flag = _STRUCT_MODE_FLAGS.get(session.mode, "--gd-tools")
            argv = [*session.common_argv(), flag, "--reports-dir", str(session.reports_dir)]
            if session.include_tests:
                argv.append("-t")
            _dispatch_cli("gd-struct", structure_cli.main, argv, logger)
        elif choice == "4":
            _run_coverage_gaps_prompted(session, logger)
        elif choice == "5":
            _dispatch_cli("gd-metrics", metrics_cli.main, [*session.common_argv()], logger)
        else:
            print(f"[ERROR] Invalid selection: '{choice}'. Choose 0-5.")


def _menu_intake_docs(session: MenuSession, logger: logging.Logger) -> None:
    """Layer 2B: File Intake & Documentation submenu (5 options).

    Dispatches gsi (normal and --clean) and gdrm (standard and -f force mode)
    with automatic 'gd_tools' -> 'gdt' target alias translation.

    Args:
        session: Active MenuSession.
        logger: Active gd-menu logger.
    """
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
            target_alias = "gdt" if session.mode == "gd_tools" else session.mode
            argv = [*session.common_argv(), "-t", target_alias]
            if choice == "4" or session.force:
                argv.append("-f")
            _dispatch_cli("gdrm", readme_cli.main, argv, logger)
        else:
            print(f"[ERROR] Invalid selection: '{choice}'. Choose 0-4.")


def _menu_backup(session: MenuSession, logger: logging.Logger) -> None:
    """Layer 2C: Backup Manager submenu (6 options).

    Dispatches gdb status audit (-s), auto-backup (-a), single target backup,
    retention pruning (-p), and single-file restore (-r).

    Args:
        session: Active MenuSession.
        logger: Active gd-menu logger.
    """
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
        if choice == "1":
            _dispatch_cli("gdb", backup_cli.main, [*session.common_argv(), "-s"], logger)
        elif choice == "2":
            _dispatch_cli("gdb", backup_cli.main, [*session.common_argv(), "-a"], logger)
        elif choice == "3":
            target = _safe_input("File or folder to back up (blank to cancel): ")
            if not target:
                print("Cancelled.")
                continue
            resolved = Path(target) if Path(target).is_absolute() else (session.root / target)
            if not resolved.exists():
                print(f"[ERROR] Target path not found: {target}")
                continue
            _dispatch_cli("gdb", backup_cli.main, [*session.common_argv(), target], logger)
        elif choice == "4":
            _dispatch_cli("gdb", backup_cli.main, [*session.common_argv(), "-p"], logger)
        elif choice == "5":
            target = _safe_input("Relative path to restore (blank to cancel): ")
            if not target:
                print("Cancelled.")
                continue
            _dispatch_cli("gdb", backup_cli.main, [*session.common_argv(), "-r", target], logger)
        else:
            print(f"[ERROR] Invalid selection: '{choice}'. Choose 0-5.")


def _switch_session_project(
    session: MenuSession,
    cfg: dict[str, Any],
    logger: logging.Logger,
) -> tuple[dict[str, Any], logging.Logger]:
    """Prompt for a registered project name and reload root, config, mode, and logger.

    Preserves existing session state untouched if the operator cancels or enters
    an unregistered project name.

    Args:
        session: Active MenuSession updated in-place on success.
        cfg: Current merged GDT configuration dictionary.
        logger: Current gd-menu logger instance.

    Returns:
        Updated (cfg, logger) tuple for the newly active project, or the
        original pair on cancellation or error.
    """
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
    session.mode = str(new_cfg.get("default_mode", session.mode))
    session.reports_dir = Path(str(new_cfg.get("workspace", {}).get("reports_dir", "reports")))
    new_logger = setup_tool_logger(
        "gd-menu", session.root, new_cfg, verbose=session.verbose, debug=session.debug
    )
    print(f"Switched project to '{new_proj}' ({session.root}).")
    return new_cfg, new_logger


def _prompt_mode_update(session: MenuSession) -> None:
    """Prompt the operator to update the active subsystem mode.

    Args:
        session: Active MenuSession whose mode attribute is updated if valid.
    """
    print(f"Available modes: {', '.join(VALID_MODES)}")
    new_mode = _safe_input(f"Enter mode [{session.mode}]: ")
    if new_mode and new_mode in VALID_MODES:
        session.mode = new_mode
    elif new_mode:
        print(f"[ERROR] Invalid mode: '{new_mode}'.")


def _menu_configure(
    session: MenuSession,
    cfg: dict[str, Any],
    logger: logging.Logger,
) -> tuple[dict[str, Any], logging.Logger]:
    """Layer 2D: Configure Session Options submenu (8 options).

    Allows live toggling of mode, include_tests, reports_dir, verbose, debug,
    force mode, and active target project without restarting gd-menu.

    Args:
        session: Active MenuSession mutated in-place.
        cfg: Current merged GDT configuration dictionary.
        logger: Current gd-menu logger instance.

    Returns:
        Updated (cfg, logger) tuple reflecting any logging or project changes.
    """
    while True:
        proj_label = session.project or "(custom root)"
        print("\n--- Configure Session Options ---")
        print(f"  1. Target Mode [{session.mode}]")
        print(f"  2. Include Tests [{'ON' if session.include_tests else 'OFF'}]")
        print(f"  3. Reports Directory [{session.reports_dir}]")
        print(f"  4. Verbose Output [{'ON' if session.verbose else 'OFF'}]")
        print(f"  5. Debug Logging [{'ON' if session.debug else 'OFF'}]")
        print(f"  6. Force Mode [{'ON' if session.force else 'OFF'}]")
        print(f"  7. Target Project [{proj_label}]")
        print("  0. Back")
        choice = _safe_input("Select [0-7]: ")
        if choice in (None, "0"):
            return cfg, logger
        if choice == "1":
            _prompt_mode_update(session)
        elif choice == "2":
            session.include_tests = not session.include_tests
        elif choice == "3":
            new_dir = _safe_input(f"Reports directory [{session.reports_dir}]: ")
            if new_dir:
                session.reports_dir = Path(new_dir)
        elif choice == "4":
            session.verbose = not session.verbose
            logger = setup_tool_logger(
                "gd-menu", session.root, cfg, verbose=session.verbose, debug=session.debug
            )
        elif choice == "5":
            session.debug = not session.debug
            logger = setup_tool_logger(
                "gd-menu", session.root, cfg, verbose=session.verbose, debug=session.debug
            )
        elif choice == "6":
            session.force = not session.force
        elif choice == "7":
            cfg, logger = _switch_session_project(session, cfg, logger)
        else:
            print(f"[ERROR] Invalid selection: '{choice}'. Choose 0-7.")


def build_parser() -> argparse.ArgumentParser:
    """Construct and return the ArgumentParser for gd-menu.

    Returns:
        Configured ArgumentParser with shared GDT flags, -m/--mode, and --reports-dir.
    """
    parser = argparse.ArgumentParser(
        prog="gd-menu",
        description="GenDesk Tools Interactive Menu (gd-menu)",
    )
    add_common_args(parser)
    parser.add_argument(
        "-m",
        "--mode",
        type=str,
        default=None,
        choices=list(VALID_MODES),
        help="Initial target subsystem mode (defaults to project default_mode or gd_tools).",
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
    # --- Initialize Project Root, Config & Session State ---
    try:
        root = resolve_project_root(
            root_dir=args.root,
            project=args.project,
            config_path=args.config,
        )
        cfg = load_gdt_config(root_dir=root, config_path=args.config, project=args.project)
    except Exception as exc:
        print(f"[ERROR] Failed to load GDT configuration: {exc}")
        return 1

    reports_dir = (
        args.reports_dir
        if args.reports_dir is not None
        else Path(str(cfg.get("workspace", {}).get("reports_dir", "reports")))
    )
    mode = str(args.mode) if args.mode else str(cfg.get("default_mode", "gd_tools"))
    session = MenuSession(
        root=root,
        project=args.project,
        config_path=args.config,
        mode=mode,
        reports_dir=reports_dir,
        verbose=bool(args.verbose),
        debug=bool(args.debug),
        prompts=True,
    )
    logger = setup_tool_logger("gd-menu", root, cfg, verbose=session.verbose, debug=session.debug)

    # --- Layer 1 Main Menu Loop ---
    while True:
        print(f"\n=== GenDesk Tools ({session.status_banner()}) ===")
        print("  1. Code Quality & Reports")
        print("  2. File Intake & Docs")
        print("  3. Backup Manager (gdb)")
        print("  4. Configure Session Options")
        print("  5. Show Current Session")
        print("  0. Exit")
        choice = _safe_input("Select [0-5]: ")
        if choice in (None, "0"):
            print("Exiting GenDesk Tools.")
            return 0
        if choice == "1":
            _menu_quality(session, logger)
        elif choice == "2":
            _menu_intake_docs(session, logger)
        elif choice == "3":
            _menu_backup(session, logger)
        elif choice == "4":
            cfg, logger = _menu_configure(session, cfg, logger)
        elif choice == "5":
            print(f"Active Project: {session.project or '(custom root)'}")
            print(f"Workspace Root: {session.root}")
            print(f"Active Config: {session.status_banner()}")
        else:
            print(f"[ERROR] Invalid selection: '{choice}'. Choose 0-5.")


def main(argv: list[str] | None = None) -> None:
    """Parse CLI arguments, launch the interactive menu, and exit cleanly.

    Args:
        argv: Optional argument list; defaults to sys.argv[1:] when None.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    sys.exit(run_menu(args))
