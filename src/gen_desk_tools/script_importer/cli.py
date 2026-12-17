"""Path: src/gen_desk_tools/script_importer/cli.py

Command-line interface entrypoint for GenDesk Script Importer (gd-import / gsi).

Operational Role:
    Registers shared gen_desk_tools.core CLI flags and mutating safety flags
    (-f/--force, --no-prompts) alongside standalone -c/--clean and
    -n/--dry-run, forwarding --project / --root / --config / -q to
    script_importer.intake.run_intake().

Functions:
    build_parser: Construct the ArgumentParser for gd-import.
    main: Parse CLI arguments and execute the intake pipeline.
"""

from __future__ import annotations

import argparse
import sys

from gen_desk_tools.core.cli import add_common_args, add_safety_args
from gen_desk_tools.script_importer.intake import run_intake

__version__ = "1.1.0+build.3"

__all__ = [
    "build_parser",
    "main",
]


def build_parser() -> argparse.ArgumentParser:
    """Construct and return the ArgumentParser for gd-import."""
    parser = argparse.ArgumentParser(
        prog="gd-import",
        description="GenDesk Script Importer (gd-import / gsi) - Multi-Project Intake Automation.",
    )
    add_common_args(parser)
    add_safety_args(parser)
    parser.add_argument(
        "-c",
        "--clean",
        action="store_true",
        help=(
            "Delete all visible staged files in the download directory "
            "(skips importing; prompts once unless -f or -n is passed)."
        ),
    )
    parser.add_argument(
        "-n",
        "--dry-run",
        action="store_true",
        help=(
            "Preview planned relocations, skipped duplicates, or files that "
            "-c/--clean would delete without modifying disk."
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    """Parse CLI arguments, invoke the intake pipeline, and exit with its status code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    status = run_intake(
        force=args.force,
        clean=args.clean,
        dry_run=args.dry_run,
        no_prompts=args.no_prompts,
        verbose=args.verbose,
        debug=args.debug,
        quiet=args.quiet,
        root_dir=args.root,
        project=args.project,
        config_path=args.config,
    )
    sys.exit(status)
