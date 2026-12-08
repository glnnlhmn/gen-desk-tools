"""Path: src/gen_desk_tools/readme_gen/cli.py

Command-line interface entrypoint for GenDesk README Generator (gdrm).

Operational Role:
    Parses CLI arguments using shared gen_desk_tools.core flags alongside
    README-specific options (-t/--target/--scope, -f/--force, --packages-config,
    --sync-manifest) and dispatches to readme_gen.generator.run().

Functions:
    build_parser: Construct the ArgumentParser for gdrm.
    main: Parse CLI arguments and execute the generator.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from gen_desk_tools.core.cli import add_common_args
from gen_desk_tools.readme_gen.generator import run

__version__ = "1.0.2+build.1"

__all__ = [
    "build_parser",
    "main",
]


def build_parser() -> argparse.ArgumentParser:
    """Construct and return the ArgumentParser for gdrm."""
    parser = argparse.ArgumentParser(
        prog="gdrm",
        description="Dynamic AST-driven package README.md generator for GenDesk projects.",
    )
    add_common_args(parser)
    parser.add_argument(
        "target_pos",
        nargs="?",
        default=None,
        help="Optional scope alias or path prefix (e.g. 'src', 'gda', 'cli', 'src/gda/model').",
    )
    parser.add_argument(
        "-t",
        "--target",
        "--scope",
        dest="target_opt",
        type=str,
        default=None,
        help="Optional named scope alias or package path prefix.",
    )
    parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help="Unconditionally rewrite every target README.md without prompting or skipping.",
    )
    parser.add_argument(
        "--packages-config",
        type=Path,
        default=None,
        help="Path to a custom TOML package manifest.",
    )
    parser.add_argument(
        "--sync-manifest",
        action="store_true",
        help="Discover packages under src/ and write/update config/readme_gen.toml.",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    """Parse CLI arguments, invoke the README generator, and exit with its status code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    target_selected = args.target_opt or args.target_pos
    exit_code = run(
        target=target_selected,
        force=args.force,
        verbose=args.verbose,
        debug=args.debug,
        root_dir=args.root,
        project=args.project,
        config_path=args.config,
        packages_config=args.packages_config,
        sync_manifest=args.sync_manifest,
    )
    sys.exit(exit_code)
