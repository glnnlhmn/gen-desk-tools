"""Path: tests/test_gen_desk_tools/test_radon_report/test_cli.py

Unit, regression, and integration tests for gen_desk_tools.radon_report.cli.
"""

from __future__ import annotations

import importlib
import re
import runpy
from pathlib import Path
from unittest.mock import patch

import pytest

from gen_desk_tools.radon_report.cli import build_parser, main, run

__version__ = "1.0.2+build.2"

# ==========================================================================
# GROUP 1: Smoke & Primary Entrypoints
# Note: End-to-end CLI invocation via main() and python -m execution.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.integration
def test_main_executes_default_mode_and_exits_zero(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify main() generates the default gd_tools Radon report and exits with code 0."""
    pkg = tmp_path / "src" / "gen_desk_tools"
    pkg.mkdir(parents=True)
    (pkg / "mod.py").write_text("VALUE = 42\n", encoding="utf-8")

    with pytest.raises(SystemExit) as exc_info:
        main(["--root", str(tmp_path)])

    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert "Radon report written to" in captured.out
    reports = list((tmp_path / "reports").glob("gd-radon_gd_tools_*.txt"))
    assert len(reports) == 1
    assert re.match(r"^gd-radon_gd_tools_\d{8}_\d{6}\.txt$", reports[0].name)


@pytest.mark.integration
def test_module_entrypoint_invokes_cli_main(tmp_path: Path) -> None:
    """Verify python -m gen_desk_tools.radon_report delegates to cli.main()."""
    with (
        patch("sys.argv", ["gd-radon", "--root", str(tmp_path), "-q"]),
        pytest.raises(SystemExit) as exc_info,
    ):
        runpy.run_module("gen_desk_tools.radon_report.__main__", run_name="__main__")
    assert exc_info.value.code == 0


# ==========================================================================
# GROUP 2: Argument Parsing, Project/Scope Routing & Error Branches
# Note: Parametrized --scope/--include-tests flags, --project routing, and -q.
# ==========================================================================


@pytest.mark.unit
@pytest.mark.parametrize(
    ("argv", "expected_scope", "expected_tests", "expected_project", "expected_quiet"),
    [
        (["--scope", "gda", "--include-tests"], "gda", True, None, False),
        (["--scope", "all", "-q"], "all", False, None, True),
        (
            ["--project", "gen-desk-tools", "--scope", "gd_tools", "--include-tests"],
            "gd_tools",
            True,
            "gen-desk-tools",
            False,
        ),
        ([], None, False, None, False),
    ],
    ids=["scope_include_tests", "all_quiet", "project_with_scope", "defaults"],
)
def test_build_parser_parses_standardized_flags(
    argv: list[str],
    expected_scope: str | None,
    expected_tests: bool,
    expected_project: str | None,
    expected_quiet: bool,
) -> None:
    """Verify build_parser accepts --scope, --include-tests, --project, -q, and -n."""
    args = build_parser().parse_args([*argv, "-n", "C"])
    assert args.scope == expected_scope
    assert args.include_tests is expected_tests
    assert args.project == expected_project
    assert args.quiet is expected_quiet
    assert args.min_grade == "C"


@pytest.mark.integration
def test_run_resolves_project_and_scope_from_registry_and_honors_quiet(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify run() resolves --project/--scope from registry TOML and suppresses stdout with -q."""
    proj_root = tmp_path / "gdt_proj"
    pkg = proj_root / "src" / "gen_desk_tools"
    pkg.mkdir(parents=True)
    (pkg / "sample.py").write_text("VALUE = 1\n", encoding="utf-8")

    registry = tmp_path / "gen_desk_tools.toml"
    registry.write_text(
        f"""
default_project = "gen-desk-tools"

[projects.gen-desk-tools]
root = "{proj_root.as_posix()}"
default_mode = "gd_tools"
""".strip()
        + "\n",
        encoding="utf-8",
    )

    args = build_parser().parse_args(
        [
            "--project",
            "gen-desk-tools",
            "--config",
            str(registry),
            "--scope",
            "gd_tools",
            "--quiet",
        ]
    )
    assert run(args) == 0
    assert capsys.readouterr().out == ""
    assert len(list((proj_root / "reports").glob("gd-radon_gd_tools_*.txt"))) == 1


@pytest.mark.regression
def test_importing_main_module_does_not_execute_entrypoint() -> None:
    """Verify importing __main__ without __name__ == '__main__' skips main()."""
    mod = importlib.import_module("gen_desk_tools.radon_report.__main__")
    assert mod.__name__ == "gen_desk_tools.radon_report.__main__"


@pytest.mark.regression
def test_run_returns_one_when_config_or_generation_fails(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify run() returns exit code 1 on missing root or scanner runtime exceptions."""
    bad_args = build_parser().parse_args(["--root", str(tmp_path / "missing_root")])
    assert run(bad_args) == 1
    assert "Failed to load GDT configuration" in capsys.readouterr().err

    valid_args = build_parser().parse_args(["--root", str(tmp_path)])
    with patch(
        "gen_desk_tools.radon_report.cli.generate_radon_report",
        side_effect=RuntimeError("boom"),
    ):
        assert run(valid_args) == 1
    assert "Failed to generate Radon report: boom" in capsys.readouterr().err
