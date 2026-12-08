"""Path: tests/test_gen_desk_tools/test_radon_report/test_cli.py

Unit, regression, and integration tests for gen_desk_tools.radon_report.cli.
"""

from __future__ import annotations

import importlib
import runpy
from pathlib import Path
from unittest.mock import patch

import pytest

from gen_desk_tools.radon_report.cli import build_parser, main, run

__version__ = "1.0.2+build.1"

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
        main(["--root", str(tmp_path), "--reports-dir", "gtemp", "-o", "cli_radon.txt"])

    assert exc_info.value.code == 0
    captured = capsys.readouterr()
    assert "Radon report written to" in captured.out
    assert (tmp_path / "gtemp" / "cli_radon.txt").is_file()


@pytest.mark.integration
def test_module_entrypoint_invokes_cli_main(tmp_path: Path) -> None:
    """Verify python -m gen_desk_tools.radon_report delegates to cli.main()."""
    with (
        patch("sys.argv", ["gdradon", "--root", str(tmp_path), "--reports-dir", "gtemp"]),
        pytest.raises(SystemExit) as exc_info,
    ):
        runpy.run_module("gen_desk_tools.radon_report.__main__", run_name="__main__")
    assert exc_info.value.code == 0


# ==========================================================================
# GROUP 2: Argument Parsing, Project/Scope Routing & Error Branches
# Note: Parametrized scope/test flags, --project routing, and failure paths.
# ==========================================================================


@pytest.mark.unit
@pytest.mark.parametrize(
    ("argv", "expected_mode", "expected_tests", "expected_project"),
    [
        (["-m", "gda", "--include-tests"], "gda", True, None),
        (["--mode", "all", "-t"], "all", True, None),
        (
            ["--project", "gen-desk-tools", "--scope", "gd_tools", "--tests"],
            "gd_tools",
            True,
            "gen-desk-tools",
        ),
        ([], None, False, None),
    ],
    ids=["short_mode_include_tests", "long_mode_short_t", "project_with_scope", "defaults"],
)
def test_build_parser_parses_structure_aligned_flags(
    argv: list[str],
    expected_mode: str | None,
    expected_tests: bool,
    expected_project: str | None,
) -> None:
    """Verify build_parser accepts -m/--mode/--scope, --project, and -t/--tests/--include-tests."""
    args = build_parser().parse_args([*argv, "--reports-dir", "out", "-n", "C", "-o", "r.txt"])
    assert args.mode == expected_mode
    assert args.include_tests is expected_tests
    assert args.project == expected_project
    assert args.reports_dir == Path("out")
    assert args.min_grade == "C"
    assert args.output == "r.txt"


@pytest.mark.integration
def test_run_resolves_project_and_scope_from_registry(tmp_path: Path) -> None:
    """Verify run() resolves --project from registry TOML and honors --scope."""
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
            "-o",
            "scoped_radon.txt",
        ]
    )
    assert run(args) == 0
    assert (proj_root / "reports" / "scoped_radon.txt").is_file()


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
