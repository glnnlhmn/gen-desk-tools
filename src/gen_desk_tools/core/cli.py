"""Path: src/gen_desk_tools/core/cli.py

Shared composable CLI argument builders and interactive prompt helpers for GDT.

Operational Role:
    Provides standardized argparse option-group builders shared across all
    GenDesk Tools subpackages and the interactive menu:
    - add_common_args(): Universal flags (--project, --root, --config,
      -v/--verbose, -q/--quiet, --debug, --version) with verbosity mutual exclusion.
    - add_scope_args(): Opt-in target scope flags (--scope, --include-tests).
    - add_safety_args(): Opt-in mutating-tool safety flags (-f/--force, --no-prompts).
    Also provides safe interactive prompt helpers (prompt_yes_no, prompt_int_default).

Functions:
    add_common_args: Register universal GDT CLI flags on an ArgumentParser.
    add_scope_args: Register opt-in --scope and --include-tests flags.
    add_safety_args: Register opt-in -f/--force and --no-prompts flags.
    prompt_yes_no: Prompt the operator for a yes/no confirmation safely.
    prompt_int_default: Prompt for an integer value with a fallback default.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _dist_version
from pathlib import Path

__version__ = "1.0.2+build.2"

__all__ = [
    "add_common_args",
    "add_safety_args",
    "add_scope_args",
    "prompt_int_default",
    "prompt_yes_no",
]


def _resolve_package_version() -> str:
    """Return the installed gen-desk-tools distribution version with a safe fallback."""
    try:
        return _dist_version("gen-desk-tools")
    except PackageNotFoundError:
        return __version__


def add_common_args(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Register universal GDT flags (--project, --root, --config, -v/-q/--debug, --version)."""
    # --- Verbosity Group (mutually exclusive) ---
    verbosity = parser.add_mutually_exclusive_group()
    verbosity.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Emit detailed informational logs to stdout.",
    )
    verbosity.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress non-error stdout output for scripts, hooks, and CI.",
    )
    verbosity.add_argument(
        "--debug",
        action="store_true",
        help="Emit debug-level diagnostics and tracebacks.",
    )

    # --- Workspace & Registry Targeting ---
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Optional path to an explicit GenDesk Tools TOML configuration file.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Optional workspace root directory override.",
    )
    parser.add_argument(
        "--project",
        type=str,
        default=None,
        help="Target project name from gen_desk_tools.toml (defaults to registry default_project).",
    )

    # --- Package Version ---
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {_resolve_package_version()}",
        help="Show program version and exit.",
    )
    return parser


def add_scope_args(
    parser: argparse.ArgumentParser,
    *,
    choices: Sequence[str] | None = None,
    default: str | None = None,
    include_tests: bool = True,
) -> argparse.ArgumentParser:
    """Register opt-in --scope and (optionally) --include-tests flags."""
    scope_kwargs: dict[str, object] = {
        "type": str,
        "default": default,
        "help": "Target subsystem scope within the selected project.",
    }
    if choices is not None:
        scope_kwargs["choices"] = list(choices)

    parser.add_argument("--scope", **scope_kwargs)  # type: ignore[arg-type]

    if include_tests:
        parser.add_argument(
            "--include-tests",
            action="store_true",
            help="Include matching test suite directories alongside source paths.",
        )
    return parser


def add_safety_args(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Register opt-in mutating-tool safety flags (-f/--force, --no-prompts)."""
    parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="Force overwrite/action without interactive confirmation prompts.",
    )
    parser.add_argument(
        "--no-prompts",
        action="store_true",
        help="Run non-interactively, declining or skipping interactive prompts.",
    )
    return parser


def prompt_yes_no(message: str, *, default: bool = False) -> bool:
    """Prompt the operator for a yes/no answer, returning default on empty input or EOF."""
    suffix = " [Y/n]: " if default else " [y/N]: "
    try:
        raw = input(f"{message}{suffix}").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return default

    if not raw:
        return default
    if raw in ("y", "yes"):
        return True
    if raw in ("n", "no"):
        return False
    return default


def prompt_int_default(label: str, default: int, *, minimum: int = 1) -> int:
    """Prompt for an integer value, returning default on blank, invalid, or EOF input."""
    try:
        raw = input(f"{label} [{default}]: ").strip()
    except (EOFError, KeyboardInterrupt):
        return default

    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default
