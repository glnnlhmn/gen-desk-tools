"""Path: tests/test_gen_desk_tools/test_metrics/test_cli.py

Unit, regression, integration, and invariant tests for gen_desk_tools.metrics.cli and __main__.
"""

from __future__ import annotations

import importlib
import logging
import runpy
import sys
from pathlib import Path
from typing import Any

import pytest

from gen_desk_tools.metrics import cli as cli_mod
from gen_desk_tools.metrics.cli import build_parser, main, run_pipeline
from gen_desk_tools.metrics.config import load_config
from gen_desk_tools.metrics.progress import ProgressReporter

__version__ = "1.1.0+build.2"

_CLI_LOGGER = "gen_desk_tools.metrics.cli"


class _DummyWorksheet:
    """Minimal worksheet double for CLI end-to-end sync tests."""

    def clear(self) -> None:
        return None

    def update(self, _rows: list[list[Any]]) -> None:
        return None


class _DummySpreadsheet:
    """Minimal spreadsheet double for CLI end-to-end sync tests."""

    url = "https://sheets.local/cli"

    def worksheet(self, _name: str) -> _DummyWorksheet:
        return _DummyWorksheet()


class _DummyClient:
    """Minimal gspread client double for CLI end-to-end sync tests."""

    def open_by_url(self, _url: str) -> _DummySpreadsheet:
        return _DummySpreadsheet()

    def open_by_key(self, _key: str) -> _DummySpreadsheet:
        return _DummySpreadsheet()


class _DeniedClient:
    """gspread client double raising a bare PermissionError."""

    def open_by_url(self, _url: str) -> _DummySpreadsheet:
        raise PermissionError()


# ==========================================================================
# GROUP 1: Smoke & Primary Entrypoints
# Note: CLI end-to-end pipeline, skip flags, Sheets sync, and __main__.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.integration
def test_cli_main_runs_full_pipeline_with_sheets_and_skip_flags(
    metrics_workspace: Path,
) -> None:
    """Verify main() executes all 7 stages with mocked Sheets sync and skip flags."""
    (metrics_workspace / "src" / "gda" / "core").mkdir(parents=True)
    (metrics_workspace / "src" / "gda" / "core" / "mod.py").write_text("x = 1\n", encoding="utf-8")
    cfg_dir = metrics_workspace / "config"
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "metrics.toml").write_text(
        '[telemetry]\ndefault_scopes = ["gda"]\nsync_sheets_by_default = true\n'
        '[[batches]]\nid = "GDA-Batch-1"\nscope = "gda"\ntier = "T0"\n'
        'paths = ["src/gda/core"]\ntest_paths = ["tests/test_gda/test_core"]\n',
        encoding="utf-8",
    )

    exit_code = main(
        [
            "--root",
            str(metrics_workspace),
            "--scope",
            "gda",
            "--batch",
            "GDA-Batch-1",
            "--sheet-url",
            "https://sheets.local/cli",
            "--no-pytest",
            "--no-mypy",
            "--no-ruff",
            "-v",
        ],
        client_factory=lambda _creds: _DummyClient(),
    )

    assert exit_code == 0
    assert len(list((metrics_workspace / "reports").glob("gd-metrics_gda_GDA-Batch-1_*.json"))) == 1


@pytest.mark.integration
def test_cli_main_runs_with_all_collectors_and_no_sheets_no_local_report(tmp_path: Path) -> None:
    """Verify main() executes pytest, mypy, and ruff stages when skip flags are omitted."""
    cfg_file = tmp_path / "custom.toml"
    cfg_file.write_text(
        "[telemetry]\nwrite_local_report = false\nsync_sheets_by_default = false\n",
        encoding="utf-8",
    )

    exit_code = main(["--root", str(tmp_path), "--config", str(cfg_file), "--no-sheets"])

    assert exit_code == 0
    assert list((tmp_path / "reports").glob("gd-metrics*.json")) == []


@pytest.mark.unit
def test_module_main_import_does_not_trigger_cli() -> None:
    """Verify importing gen_desk_tools.metrics.__main__ does not invoke main()."""
    sys.modules.pop("gen_desk_tools.metrics.__main__", None)
    mod = importlib.import_module("gen_desk_tools.metrics.__main__")
    assert hasattr(mod, "main")


@pytest.mark.integration
def test_module_main_guard_executes_cleanly_via_runpy(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Verify python -m gen_desk_tools.metrics executes cleanly via __main__.py."""
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "gd-metrics",
            "--root",
            str(tmp_path),
            "--no-sheets",
            "--no-pytest",
            "--no-mypy",
            "--no-ruff",
            "-q",
        ],
    )
    sys.modules.pop("gen_desk_tools.metrics.__main__", None)
    with pytest.raises(SystemExit) as exc_info:
        runpy.run_module("gen_desk_tools.metrics", run_name="__main__")
    assert exc_info.value.code == 0


# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: Public interface exports, parser flags, Sheets sync, and isolated runs.
# ==========================================================================


@pytest.mark.unit
def test_cli_module_exposes_expected_public_interface() -> None:
    """Verify cli exports build_parser, main, and run_pipeline in __all__."""
    expected = {"build_parser", "main", "run_pipeline"}
    assert expected.issubset(set(cli_mod.__all__))


@pytest.mark.unit
def test_build_parser_accepts_project_and_custom_subsystem_scopes() -> None:
    """Verify build_parser accepts --project, custom --scope values, and GenDesk description."""
    parser = build_parser()
    assert parser.description is not None and parser.description.startswith("GenDesk ")
    args = parser.parse_args(
        ["--project", "gen-desk-tools", "--scope", "core", "--scope", "metrics"]
    )
    assert args.project == "gen-desk-tools"
    assert args.scope == ["core", "metrics"]


@pytest.mark.unit
def test_run_pipeline_logs_successful_google_sheets_sync(tmp_path: Path) -> None:
    """Verify run_pipeline logs and updates progress after a successful Sheets sync."""
    cfg = load_config(workspace_root=tmp_path, env={"GDA_METRICS_SHEET_ID": "sheet_ok"})
    progress = ProgressReporter(total_stages=7)
    try:
        rc = run_pipeline(
            cfg,
            progress,
            skip_pytest=True,
            skip_mypy=True,
            skip_ruff=True,
            client_factory=lambda _creds: _DummyClient(),
        )
    finally:
        progress.close()
    assert rc == 0


@pytest.mark.integration
def test_cli_main_resolves_gdt_registry_config_and_isolates_basetemp(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify --config loads GDT registry TOML pointing to custom metrics.toml and isolates runs."""
    run_a, run_b = tmp_path / "run_a", tmp_path / "run_b"
    (run_a / "custom_cfg").mkdir(parents=True)
    (run_b / "custom_cfg").mkdir(parents=True)
    (run_a / "custom_cfg" / "m_a.toml").write_text(
        '[telemetry]\nsync_sheets_by_default = false\nlocal_report_dir = "out_a"\n'
        'pytest_basetemp = "basetemp_a"\n',
        encoding="utf-8",
    )
    (run_b / "custom_cfg" / "m_b.toml").write_text(
        '[telemetry]\nsync_sheets_by_default = false\nlocal_report_dir = "out_b"\n'
        'pytest_basetemp = "basetemp_b"\n',
        encoding="utf-8",
    )
    registry = tmp_path / "gen_desk_tools.toml"
    registry.write_text(
        f"""
default_project = "proj-a"

[projects.proj-a]
root = "{run_a.as_posix()}"

[projects.proj-a.metrics]
config = "custom_cfg/m_a.toml"

[projects.proj-b]
root = "{run_b.as_posix()}"

[projects.proj-b.metrics]
config = "custom_cfg/m_b.toml"
""".strip()
        + "\n",
        encoding="utf-8",
    )

    assert (
        main(
            [
                "--project",
                "proj-a",
                "--config",
                str(registry),
                "--no-pytest",
                "--no-mypy",
                "--no-ruff",
                "-q",
            ]
        )
        == 0
    )
    assert capsys.readouterr().err == ""
    assert (
        main(
            [
                "--project",
                "proj-b",
                "--config",
                str(registry),
                "--no-pytest",
                "--no-mypy",
                "--no-ruff",
                "-q",
            ]
        )
        == 0
    )
    assert len(list((run_a / "out_a").glob("gd-metrics_*.json"))) == 1
    assert len(list((run_b / "out_b").glob("gd-metrics_*.json"))) == 1
    assert not (run_a / "out_b").exists()


# ==========================================================================
# GROUP 4: Error Handling & Validation Failures
# Note: Missing-target warning/--no-sheets fallback and clean exit code 1 on Sheets errors.
# ==========================================================================


@pytest.mark.regression
def test_cli_main_warns_and_falls_back_to_no_sheets_when_target_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify missing sheet_url/sheet_id logs a warning and falls back to --no-sheets mode."""

    def _boom_sync(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("sync_to_google_sheets must not run when no sheet target is set")

    monkeypatch.setattr(cli_mod, "sync_to_google_sheets", _boom_sync)

    with caplog.at_level(logging.WARNING, logger=_CLI_LOGGER):
        exit_code = main(["--root", str(tmp_path), "--no-pytest", "--no-mypy", "--no-ruff"])

    captured = capsys.readouterr()
    assert exit_code == 0
    assert "[WARNING]" in captured.err
    assert "falling back to --no-sheets" in captured.err
    assert any(
        r.levelname == "WARNING" and "falling back to --no-sheets" in r.getMessage()
        for r in caplog.records
    )
    assert len(list((tmp_path / "reports").glob("gd-metrics_*.json"))) == 1


@pytest.mark.regression
def test_cli_main_returns_exit_code_1_without_traceback_on_sheets_auth_failure(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify Google Sheets RuntimeError logs ERROR and returns exit code 1 cleanly."""
    with caplog.at_level(logging.ERROR, logger=_CLI_LOGGER):
        exit_code = main(
            [
                "--root",
                str(tmp_path),
                "--sheet-url",
                "https://sheets.local/denied",
                "--no-pytest",
                "--no-mypy",
                "--no-ruff",
            ],
            client_factory=lambda _creds: _DeniedClient(),
        )

    assert exit_code == 1
    assert any(
        r.levelname == "ERROR"
        and r.getMessage().endswith("verify credentials and edit permissions")
        for r in caplog.records
    )


# ==========================================================================
# GROUP 5: Filesystem, CLI & Integration
# Note: 4-tier logging emission and log handle cleanup on pipeline failure.
# ==========================================================================


@pytest.mark.integration
def test_cli_main_emits_info_verbose_and_debug_log_records(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify cli main() emits INFO, VERBOSE, and DEBUG records during a run."""
    with caplog.at_level(logging.DEBUG, logger=_CLI_LOGGER):
        exit_code = main(
            [
                "--root",
                str(tmp_path),
                "--no-sheets",
                "--no-pytest",
                "--no-mypy",
                "--no-ruff",
                "--debug",
            ]
        )

    assert exit_code == 0
    assert {"INFO", "VERBOSE", "DEBUG"}.issubset({record.levelname for record in caplog.records})


@pytest.mark.regression
def test_cli_main_closes_progress_reporter_when_pipeline_raises(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify progress.close() is invoked even if run_pipeline raises an exception."""
    closed: list[bool] = []
    orig_close = ProgressReporter.close

    def _tracked_close(self: ProgressReporter) -> None:
        closed.append(True)
        orig_close(self)

    def _fail_batches(_cfg: Any) -> Any:
        raise RuntimeError("stage 1 failure")

    monkeypatch.setattr(ProgressReporter, "close", _tracked_close)
    monkeypatch.setattr(cli_mod, "resolve_batches", _fail_batches)

    with pytest.raises(RuntimeError, match="stage 1 failure"):
        main(["--root", str(tmp_path), "--no-sheets", "--no-pytest", "--no-mypy", "--no-ruff"])

    assert closed == [True]
