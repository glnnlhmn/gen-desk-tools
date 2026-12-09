"""Path: src/gen_desk_tools/menu/cli.py

CLI parser, Layer 1 main menu loop, and entrypoint for gd-menu.

Operational Role:
    Builds the ``gd-menu`` ArgumentParser using shared composable CLI option
    builders, initializes ``MenuSession``, and orchestrates the Layer 1 main
    menu loop dispatching into Layer 2 submenu handlers.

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

from gen_desk_tools.core.cli import add_common_args, add_scope_args
from gen_desk_tools.menu.handlers import (
    _menu_backup,
    _menu_configure,
    _menu_intake_docs,
    _menu_quality,
    _safe_input,
    _show_current_session,
)
from gen_desk_tools.menu.session import VALID_MODES, MenuSession, _init_session

__version__ = "1.1.0+build.1"

__all__ = [
    "build_parser",
    "main",
    "run_menu",
]

# Layer 1 menu dispatch table for stateless submenu/info actions.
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
    print("  3. Backup Manager (gd-backup)")
    print("  4. Configure Session Options")
    print("  5. Show Current Session")
    print("  0. Exit")


def build_parser() -> argparse.ArgumentParser:
    """Construct and return the ArgumentParser for gd-menu.

    Returns:
        Configured ArgumentParser with shared GDT flags, --scope, and --include-tests.
    """
    parser = argparse.ArgumentParser(
        prog="gd-menu",
        description="GenDesk Tools Interactive Menu (gd-menu)",
    )
    add_common_args(parser)
    add_scope_args(
        parser,
        choices=list(VALID_MODES),
        include_tests=True,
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
        if not session.quiet:
            _print_main_menu(session)
        choice = _safe_input("Select [0-5]: ")
        if choice in (None, "0"):
            if not session.quiet:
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
