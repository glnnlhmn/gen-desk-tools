"""Path: tests/test_gen_desk_tools/test_structure/test_cli.py

Unit, regression, and integration tests for gen_desk_tools.structure.cli and __main__.
"""

from __future__ import annotations

import importlib
import re
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from gen_desk_tools.structure import cli

__version__ = "1.1.0+build.1"

# ==========================================================================
# GROUP 1: Smoke & Argument Parsing
# Note: Default gda mode, --scope/--project flags, subsystem flags, and -l.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.unit
def test_build_parser_and_resolve_mode_handle_defaults_and_flags() -> None:
    """Verify default mode is gda, default level is 7, and flags resolve accurately."""
    parser = cli.build_parser()

    default_args = parser.parse_args([])
    assert cli.resolve_mode(default_args) == "gda"
    assert default_args.level == 7
    assert default_args.include_tests is False

    custom_args = parser.parse_args(["--gen-desk", "--include-tests", "-l", "4"])
    assert cli.resolve_mode(custom_args) == "gen_desk"
    assert custom_args.include_tests is True
    assert custom_args.level == 4

    scoped_args = parser.parse_args(["--project", "gen-desk-tools", "--scope", "gd_tools"])
    assert scoped_args.project == "gen-desk-tools"
    assert cli.resolve_mode(scoped_args) == "gd_tools"


@pytest.mark.integration
def test_run_generates_report_and_returns_zero(
    gdt_workspace: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify run() writes the timestamped report into configured reports_dir and returns 0."""
    (gdt_workspace / "src" / "gen_desk_tools" / "demo.py").write_text("x = 1\n", encoding="utf-8")
    parser = cli.build_parser()

    code = cli.run(
        parser.parse_args(["--root", str(gdt_workspace), "--gd-tools", "--include-tests"])
    )

    out = capsys.readouterr().out
    assert code == 0
    assert "Report file created:" in out
    reports = list((gdt_workspace / "reports").glob("gd-struct_gd_tools_*.txt"))
    assert len(reports) == 1
    assert re.match(r"^gd-struct_gd_tools_\d{8}_\d{6}\.txt$", reports[0].name)


@pytest.mark.integration
def test_run_resolves_project_and_scope_from_registry_and_honors_quiet(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify run() resolves --project/--scope from registry TOML and suppresses stdout with -q."""
    proj_root = tmp_path / "gdt_proj"
    pkg = proj_root / "src" / "gen_desk_tools"
    pkg.mkdir(parents=True)
    (pkg / "demo.py").write_text("x = 1\n", encoding="utf-8")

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

    parser = cli.build_parser()
    args = parser.parse_args(
        ["--project", "gen-desk-tools", "--config", str(registry), "--scope", "gd_tools", "-q"]
    )
    assert cli.run(args) == 0
    assert capsys.readouterr().out == ""
    assert len(list((proj_root / "reports").glob("gd-struct_gd_tools_*.txt"))) == 1


# ==========================================================================
# GROUP 2: Error Branches, main(), & __main__ Shim
# Note: Config load failure, scanner failure, sys.exit, and runpy execution.
# ==========================================================================


@pytest.mark.regression
def test_run_returns_one_on_config_or_scanner_errors(gdt_workspace: Path) -> None:
    """Verify run() returns 1 when config loading or report generation fails."""
    parser = cli.build_parser()

    bad_cfg = parser.parse_args(
        ["--root", str(gdt_workspace), "--config", str(gdt_workspace / "missing.toml")]
    )
    assert cli.run(bad_cfg) == 1

    with patch(
        "gen_desk_tools.structure.cli.generate_structure_report",
        side_effect=RuntimeError("git failed"),
    ):
        assert cli.run(parser.parse_args(["--root", str(gdt_workspace), "-g"])) == 1


@pytest.mark.unit
def test_main_and_package_main_module_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify cli.main() exits with run()'s code and __main__ delegates to cli.main()."""
    with patch.object(cli, "run", return_value=0), pytest.raises(SystemExit) as exc_info:
        cli.main(["--gd"])
    assert exc_info.value.code == 0

    called: list[bool] = []
    monkeypatch.setattr(cli, "main", lambda: called.append(True))

    importlib.import_module("gen_desk_tools.structure.__main__")
    assert called == []

    monkeypatch.delitem(sys.modules, "gen_desk_tools.structure.__main__", raising=False)
    runpy.run_module("gen_desk_tools.structure", run_name="__main__")
    assert called == [True]
