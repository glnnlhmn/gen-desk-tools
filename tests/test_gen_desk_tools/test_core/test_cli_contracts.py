"""Path: tests/test_gen_desk_tools/test_core/test_cli_contracts.py

Cross-CLI contract and integrity tests for all 8 GenDesk Tools entrypoints.

Operational Role:
    Enforces Issue #47 invariants across every subpackage CLI parser:
    - Canonical prog= naming (gd-menu, gd-import, gd-backup, gd-metrics,
      gd-radon, gd-struct, gd-readme, gd-gaps) and pyproject.toml parity.
    - Universal add_common_args() flags (-h/--help, --project, --root, --config,
      -v/--verbose, -q/--quiet, --debug, --version).
    - Mutual exclusion among -q/--quiet, -v/--verbose, and --debug.
    - Absence of retired flags (--prompts, --reports-dir, -o, --output,
      --output-dir, -t, --packages-config).
    - Opt-in safety flags (-f/--force, --no-prompts) on mutating tools.
"""

from __future__ import annotations

import argparse
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest

from gen_desk_tools.backup_mgr.cli import build_parser as backup_parser
from gen_desk_tools.coverage_gaps.cli import build_parser as gaps_parser
from gen_desk_tools.menu import build_parser as menu_parser
from gen_desk_tools.metrics.cli import build_parser as metrics_parser
from gen_desk_tools.radon_report.cli import build_parser as radon_parser
from gen_desk_tools.readme_gen.cli import build_parser as readme_parser
from gen_desk_tools.script_importer.cli import build_parser as import_parser
from gen_desk_tools.structure.cli import build_parser as structure_parser

__version__ = "1.0.2+build.1"

_CLI_PARSERS: tuple[tuple[str, Callable[[], argparse.ArgumentParser]], ...] = (
    ("gd-menu", menu_parser),
    ("gd-import", import_parser),
    ("gd-backup", backup_parser),
    ("gd-metrics", metrics_parser),
    ("gd-radon", radon_parser),
    ("gd-struct", structure_parser),
    ("gd-readme", readme_parser),
    ("gd-gaps", gaps_parser),
)

_UNIVERSAL_OPTIONS: frozenset[str] = frozenset(
    {
        "-h",
        "--help",
        "--project",
        "--root",
        "--config",
        "-v",
        "--verbose",
        "-q",
        "--quiet",
        "--debug",
        "--version",
    }
)

_RETIRED_OPTIONS: frozenset[str] = frozenset(
    {
        "--prompts",
        "--reports-dir",
        "-o",
        "--output",
        "--output-dir",
        "-t",
        "--packages-config",
    }
)

_MUTATING_PARSERS: tuple[tuple[str, Callable[[], argparse.ArgumentParser]], ...] = (
    ("gd-import", import_parser),
    ("gd-backup", backup_parser),
    ("gd-readme", readme_parser),
)


# ==========================================================================
# GROUP 1: Smoke & Primary Entrypoints
# Note: Canonical prog= names and pyproject.toml [project.scripts] parity.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.integrity
def test_pyproject_scripts_match_canonical_gd_entrypoints() -> None:
    """Verify pyproject.toml exposes canonical gd-* commands and sole gsi alias."""
    repo_root = Path(__file__).resolve().parents[3]
    pyproject_data = tomllib.loads((repo_root / "pyproject.toml").read_text(encoding="utf-8"))
    scripts: dict[str, str] = pyproject_data["project"]["scripts"]

    expected_scripts = {
        "gd-menu": "gen_desk_tools.menu:main",
        "gd-import": "gen_desk_tools.script_importer.cli:main",
        "gsi": "gen_desk_tools.script_importer.cli:main",
        "gd-backup": "gen_desk_tools.backup_mgr.cli:main",
        "gd-metrics": "gen_desk_tools.metrics.cli:main",
        "gd-radon": "gen_desk_tools.radon_report.cli:main",
        "gd-struct": "gen_desk_tools.structure.cli:main",
        "gd-readme": "gen_desk_tools.readme_gen.cli:main",
        "gd-gaps": "gen_desk_tools.coverage_gaps.cli:main",
    }
    assert scripts == expected_scripts


@pytest.mark.integrity
@pytest.mark.parametrize(("expected_prog", "parser_factory"), _CLI_PARSERS)
def test_all_cli_parsers_declare_canonical_prog_names(
    expected_prog: str,
    parser_factory: Callable[[], argparse.ArgumentParser],
) -> None:
    """Verify every subcommand ArgumentParser sets prog= to its canonical gd-* name."""
    parser = parser_factory()
    assert parser.prog == expected_prog


# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: Universal add_common_args() and opt-in add_safety_args() parity.
# ==========================================================================


@pytest.mark.integrity
@pytest.mark.parametrize(("expected_prog", "parser_factory"), _CLI_PARSERS)
def test_all_cli_parsers_register_universal_common_options(
    expected_prog: str,
    parser_factory: Callable[[], argparse.ArgumentParser],
) -> None:
    """Verify every CLI parser registers all universal GDT option strings."""
    parser = parser_factory()
    registered = set(parser._option_string_actions)
    missing = sorted(_UNIVERSAL_OPTIONS - registered)
    assert not missing, f"{expected_prog} missing universal options: {missing}"


@pytest.mark.integrity
@pytest.mark.parametrize(("expected_prog", "parser_factory"), _MUTATING_PARSERS)
def test_mutating_cli_parsers_register_safety_flags(
    expected_prog: str,
    parser_factory: Callable[[], argparse.ArgumentParser],
) -> None:
    """Verify mutating CLIs expose -f/--force and --no-prompts via add_safety_args()."""
    parser = parser_factory()
    registered = set(parser._option_string_actions)
    assert {"-f", "--force", "--no-prompts"}.issubset(registered), expected_prog


# ==========================================================================
# GROUP 4: Error Handling & Validation Failures
# Note: Mutual exclusion across -q/--quiet, -v/--verbose, and --debug.
# ==========================================================================


@pytest.mark.regression
@pytest.mark.parametrize(("expected_prog", "parser_factory"), _CLI_PARSERS)
@pytest.mark.parametrize(
    "conflict_argv",
    [
        ["-q", "-v"],
        ["-q", "--debug"],
        ["-v", "--debug"],
    ],
    ids=["quiet_verbose", "quiet_debug", "verbose_debug"],
)
def test_all_cli_parsers_reject_conflicting_verbosity_flags(
    expected_prog: str,
    parser_factory: Callable[[], argparse.ArgumentParser],
    conflict_argv: list[str],
) -> None:
    """Verify -q, -v, and --debug cannot be combined on any GDT CLI parser."""
    parser = parser_factory()
    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args(conflict_argv)
    assert exc_info.value.code == 2, expected_prog


# ==========================================================================
# GROUP 6: Integrity & Invariants
# Note: Retired CLI flags never reappear on any subcommand parser.
# ==========================================================================


@pytest.mark.integrity
@pytest.mark.parametrize(("expected_prog", "parser_factory"), _CLI_PARSERS)
def test_all_cli_parsers_exclude_retired_and_colliding_flags(
    expected_prog: str,
    parser_factory: Callable[[], argparse.ArgumentParser],
) -> None:
    """Verify retired flags (--prompts, --reports-dir, -o, -t, --packages-config) are absent."""
    parser = parser_factory()
    registered = set(parser._option_string_actions)
    leaked = sorted(_RETIRED_OPTIONS & registered)
    assert not leaked, f"{expected_prog} leaked retired options: {leaked}"
