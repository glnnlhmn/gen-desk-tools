"""Path: src/gen_desk_tools/radon_report/cli.py

Command-line interface entrypoint for GenDesk Radon Report (gd-radon).

Operational Role:
    Exposes universal GDT flags alongside --scope, --include-tests, and
    -n/--min-grade to generate combined CC, MI, and RAW reports into the
    configured reports directory with standardized timestamped filenames.

Functions:
    build_parser: Construct the ArgumentParser for gd-radon.
    run: Execute the requested Radon report generation and return an exit code.
    main: Parse CLI arguments and exit with run()'s status code.
"""

from __future__ import annotations

import argparse
import sys

from gen_desk_tools.core.cli import add_common_args, add_scope_args
from gen_desk_tools.core.config import load_gdt_config, resolve_project_root
from gen_desk_tools.core.logging import setup_tool_logger
from gen_desk_tools.core.workspace import resolve_operational_dir
from gen_desk_tools.radon_report.scanner import MODE_TARGETS, generate_radon_report

__version__ = "1.0.2+build.2"

__all__ = [
    "build_parser",
    "main",
    "run",
]


def build_parser() -> argparse.ArgumentParser:
    """Construct and return the ArgumentParser for gd-radon."""
    parser = argparse.ArgumentParser(
        prog="gd-radon",
        description="GenDesk Radon Report (gd-radon) - Combined CC, MI, and RAW static analysis reports.",
    )
    add_common_args(parser)
    add_scope_args(
        parser,
        choices=sorted([*MODE_TARGETS, "all"]),
        include_tests=True,
    )
    parser.add_argument(
        "-n",
        "--min-grade",
        type=str,
        default=None,
        help="Optional minimum/maximum Radon grade filter (-n) passed to cc/mi.",
    )
    return parser


def run(args: argparse.Namespace) -> int:
    """Execute the Radon report generator and return a POSIX exit code."""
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
        "gd-radon",
        root,
        cfg,
        verbose=args.verbose,
        debug=args.debug,
        quiet=args.quiet,
    )
    reports_dir = resolve_operational_dir(root, cfg, "reports_dir", "reports")
    mode = str(args.scope) if args.scope else str(cfg.get("default_mode", "gd_tools"))

    try:
        report_path, line_count = generate_radon_report(
            mode=mode,
            include_tests=bool(args.include_tests),
            workspace_root=root,
            reports_dir=reports_dir,
            min_grade=args.min_grade,
            mode_targets=cfg.get("mode_targets"),
        )
    except Exception as exc:
        logger.error("Failed to generate Radon report: %s", exc)
        print(f"[ERROR] Failed to generate Radon report: {exc}", file=sys.stderr)
        return 1

    logger.info("RADON_REPORT: %s (%d lines)", report_path, line_count)
    if not args.quiet:
        print(f"Radon report written to {report_path} ({line_count} lines).")
    return 0


def main(argv: list[str] | None = None) -> None:
    """Parse CLI arguments, execute gd-radon, and exit with its status code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    sys.exit(run(args))
