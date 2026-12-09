"""Path: tests/test_gen_desk_tools/test_menu_navigation.py

Integration and regression tests for gen_desk_tools.menu layered submenus:
Code Quality & Reports, File Intake & Docs, Backup Manager, and Configuration.
"""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import patch

import pytest

from gen_desk_tools.menu import build_parser, run_menu

__version__ = "1.1.0+build.1"


# ==========================================================================
# GROUP 5: Filesystem, CLI & Integration — Layer 2A, 2B & 2C Submenus
# Note: Tool dispatch with standardized --scope/--include-tests flags and prompts.
# ==========================================================================


@pytest.mark.integration
def test_menu_quality_dispatches_all_tools_with_scope_and_handles_gaps_prompts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify Quality submenu dispatches gd-radon, gd-struct, gd-gaps, and gd-metrics."""
    sample = tmp_path / "src" / "demo.py"
    sample.parent.mkdir(parents=True)
    sample.write_text("\n".join(f"line_{i}" for i in range(1, 30)) + "\n", encoding="utf-8")

    # Quality with Tests OFF (1 -> 1, 3 -> 0), toggle Tests ON (4 -> 2 -> 0), then Quality (1):
    # 1 (radon), 2 (-n C), 3 (struct), 4 (cancel/missing/valid), 5 (metrics), 9 (bad), 0, 0
    inputs = iter(
        [
            "1",
            "1",
            "3",
            "0",
            "4",
            "2",
            "0",
            "1",
            "1",
            "2",
            "3",
            "4",
            "",
            "4",
            "src/missing.py",
            "4",
            "src/demo.py",
            "5",
            "",
            "5",
            "9",
            "0",
            "0",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))

    with (
        patch("gen_desk_tools.menu.handlers.radon_cli.main", return_value=0) as mock_radon,
        patch("gen_desk_tools.menu.handlers.structure_cli.main", return_value=0) as mock_struct,
        patch("gen_desk_tools.menu.handlers.metrics_cli.main", return_value=0) as mock_metrics,
    ):
        args = build_parser().parse_args(["--root", str(tmp_path)])
        assert run_menu(args) == 0

    assert mock_radon.call_count == 3
    assert mock_struct.call_count == 2
    assert mock_metrics.call_count == 1
    assert "--scope" in mock_radon.call_args_list[0].args[0]
    assert "--include-tests" not in mock_radon.call_args_list[0].args[0]
    assert "--include-tests" in mock_radon.call_args_list[1].args[0]
    assert "--scope" in mock_struct.call_args_list[0].args[0]
    assert "--include-tests" in mock_struct.call_args_list[1].args[0]

    out = capsys.readouterr().out
    assert "Cancelled." in out
    assert "[ERROR] File not found: src/missing.py" in out
    assert "[ERROR] Invalid selection: '9'" in out
    reports = list((tmp_path / "reports").glob("gd-gaps_*.txt"))
    assert len(reports) == 1
    assert re.match(r"^gd-gaps_\d{8}_\d{6}\.txt$", reports[0].name)


@pytest.mark.integration
def test_menu_intake_docs_dispatches_gd_import_and_gd_readme_with_scope(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify File Intake & Docs submenu dispatches gd-import, gd-import --clean, and gd-readme."""
    inputs = iter(["2", "1", "2", "3", "4", "9", "0", "0"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))

    with (
        patch("gen_desk_tools.menu.handlers.gsi_cli.main", return_value=0) as mock_gsi,
        patch("gen_desk_tools.menu.handlers.readme_cli.main", return_value=0) as mock_gdrm,
    ):
        args = build_parser().parse_args(["--root", str(tmp_path)])
        assert run_menu(args) == 0

    assert mock_gsi.call_count == 2
    assert mock_gdrm.call_count == 2
    gdrm_argv = mock_gdrm.call_args_list[0].args[0]
    assert "--scope" in gdrm_argv
    assert "gdt" in gdrm_argv
    assert "[ERROR] Invalid selection: '9'" in capsys.readouterr().out


@pytest.mark.integration
def test_menu_backup_dispatches_all_gd_backup_actions_and_validates_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify Backup Manager submenu dispatches all gd-backup options and validates targets."""
    target_file = tmp_path / "sample.py"
    target_file.write_text("x = 1\n", encoding="utf-8")

    # Main -> 3 (Backup): 1 (-s), 2 (-a), 3 (cancel/missing/valid), 4 (-p), 5 (cancel/valid), 9, 0
    inputs = iter(
        [
            "3",
            "1",
            "2",
            "3",
            "",
            "3",
            "missing.py",
            "3",
            "sample.py",
            "4",
            "5",
            "",
            "5",
            "sample.py",
            "9",
            "0",
            "0",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))

    with patch("gen_desk_tools.menu.handlers.backup_cli.main", return_value=0) as mock_gdb:
        args = build_parser().parse_args(["--root", str(tmp_path)])
        assert run_menu(args) == 0

    assert mock_gdb.call_count == 5
    out = capsys.readouterr().out
    assert "[ERROR] Target path not found: missing.py" in out
    assert "[ERROR] Invalid selection: '9'" in out


# ==========================================================================
# GROUP 4: Configuration Submenu & Interactive Project Switching
# Note: All 7 config toggles/inputs, project switching, and invalid inputs.
# ==========================================================================


@pytest.mark.regression
def test_menu_configure_updates_all_session_options_and_rejects_invalid_inputs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify all Configuration submenu options update session state and reject bad inputs."""
    # Main -> 9 (bad) -> 4 (Config):
    # 1 (bad mode), 1 (gda), 1 (blank), 2 (tests), 3 (gtemp), 3 (blank),
    # 4 (verbose), 5 (debug), 6 (force), 9 (bad), 0 -> 5 (Show) -> 0
    inputs = iter(
        [
            "9",
            "4",
            "1",
            "invalid_mode",
            "1",
            "gda",
            "1",
            "",
            "2",
            "3",
            "gtemp",
            "3",
            "",
            "4",
            "5",
            "6",
            "9",
            "0",
            "5",
            "0",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    valid_args = build_parser().parse_args(["--root", str(tmp_path)])

    assert run_menu(valid_args) == 0
    out = capsys.readouterr().out
    assert "[ERROR] Invalid selection: '9'" in out
    assert "[ERROR] Invalid mode: 'invalid_mode'." in out
    assert "Mode: gda" in out
    assert "Tests: ON" in out
    assert "Reports: gtemp" in out
    assert "Verbose: ON" in out
    assert "Debug: ON" in out


@pytest.mark.integration
def test_run_menu_project_routing_and_interactive_project_switch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify --project/--scope routing and interactive Target Project switching."""
    proj_a = tmp_path / "proj_a"
    proj_b = tmp_path / "proj_b"
    proj_a.mkdir()
    proj_b.mkdir()
    registry = tmp_path / "gen_desk_tools.toml"
    registry.write_text(
        f"""
default_project = "gen-desk"

[projects.gen-desk]
root = "{proj_a.as_posix()}"
default_mode = "gda"

[projects.gen-desk-tools]
root = "{proj_b.as_posix()}"
default_mode = "gd_tools"
""".strip()
        + "\n",
        encoding="utf-8",
    )

    # Main -> 4 (Config) -> 7 (blank) -> 7 (bad proj) -> 7 (gen-desk-tools) -> 0 -> 5 (Show) -> 0
    inputs = iter(["4", "7", "", "7", "unknown-proj", "7", "gen-desk-tools", "0", "5", "0"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))

    args = build_parser().parse_args(
        ["--project", "gen-desk", "--config", str(registry), "--scope", "gda"]
    )
    assert run_menu(args) == 0
    out = capsys.readouterr().out
    assert "Project: gen-desk | Mode: gda" in out
    assert "[ERROR] Failed to switch project to 'unknown-proj'" in out
    assert "Switched project to 'gen-desk-tools'" in out
    assert "Active Project: gen-desk-tools" in out
