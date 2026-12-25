"""Path: tests/test_gen_desk_tools/test_core/test_workspace_roots.py

Workspace root discovery, operational dir, report filename, and report routing tests.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from gen_desk_tools.core.workspace import (
    build_report_filename,
    expand_path,
    resolve_operational_dir,
    resolve_report_path,
    resolve_workspace_root,
)

__version__ = "1.1.0+build.6"

# ==========================================================================
# GROUP 1: Smoke & Primary Entrypoints
# Note: End-to-end root discovery from a nested workspace subdirectory.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.integration
def test_resolve_workspace_root_nested_subdir_finds_pyproject_marker(
    gdt_workspace: Path,
) -> None:
    """Verify resolve_workspace_root walks upward to the directory containing pyproject.toml."""
    nested = gdt_workspace / "src" / "gen_desk_tools"
    assert resolve_workspace_root(start_dir=nested) == gdt_workspace.resolve()


# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: Explicit root overrides, operational directories, and report routing.
# ==========================================================================


@pytest.mark.unit
def test_resolve_workspace_root_explicit_absolute_path_returns_target(
    tmp_path: Path,
) -> None:
    """Verify an explicit absolute cfg_root directory is returned directly."""
    custom_root = tmp_path / "custom_repo"
    custom_root.mkdir()
    assert resolve_workspace_root(cfg_root=custom_root) == custom_root.resolve()


@pytest.mark.unit
def test_resolve_workspace_root_explicit_relative_path_resolves_against_start_dir(
    tmp_path: Path,
) -> None:
    """Verify an explicit relative cfg_root resolves relative to start_dir."""
    sub_root = tmp_path / "workspace_a"
    sub_root.mkdir()
    assert resolve_workspace_root(cfg_root="workspace_a", start_dir=tmp_path) == sub_root.resolve()


@pytest.mark.unit
def test_build_report_filename_formats_program_scope_batch_and_timestamp() -> None:
    """Verify build_report_filename formats <program>[_<scope>][_<batch>]_YYYYMMDD_HHMMSS.<ext>."""
    fixed_ts = datetime(2026, 12, 9, 11, 30, 45)

    assert build_report_filename("gd-gaps", timestamp=fixed_ts) == "gd-gaps_20261209_113045.txt"
    assert (
        build_report_filename("gd-radon", scope="gd_tools", timestamp=fixed_ts)
        == "gd-radon_gd_tools_20261209_113045.txt"
    )
    assert (
        build_report_filename(
            "gd-metrics",
            scope="gda",
            batch="GDA-Batch-1",
            ext=".json",
            timestamp=fixed_ts,
        )
        == "gd-metrics_gda_GDA-Batch-1_20261209_113045.json"
    )
    assert re.match(r"^gd-struct_\d{8}_\d{6}\.txt$", build_report_filename("gd-struct"))


@pytest.mark.integration
def test_resolve_operational_dir_supports_in_root_and_absolute_paths(tmp_path: Path) -> None:
    """Verify resolve_operational_dir anchors relative paths and preserves absolute paths."""
    ext_archive = tmp_path / "external_archive"
    cfg = {"workspace": {"archive_dir": str(ext_archive), "logs_dir": "custom_logs"}}

    assert resolve_operational_dir(tmp_path, cfg, "archive_dir", "archive") == ext_archive.resolve()
    logs_dir = resolve_operational_dir(tmp_path, cfg, "logs_dir", "logs", create_dir=True)
    assert logs_dir == (tmp_path / "custom_logs").resolve()
    assert logs_dir.is_dir()


@pytest.mark.unit
def test_resolve_operational_dir_override_dir_takes_precedence_over_workspace_cfg(
    tmp_path: Path,
) -> None:
    """Verify explicit override_dir bypasses configured workspace directory lookup."""
    cfg = {"workspace": {"logs_dir": "configured_logs"}}
    explicit_dir = tmp_path / "explicit_logs"

    resolved = resolve_operational_dir(
        tmp_path,
        cfg,
        "logs_dir",
        "default_logs",
        override_dir=explicit_dir,
    )
    assert resolved == explicit_dir.resolve()


@pytest.mark.integration
def test_resolve_report_path_uses_configured_reports_dir_and_creates_dir(tmp_path: Path) -> None:
    """Verify resolve_report_path anchors to cfg workspace.reports_dir and creates it."""
    cfg = {"workspace": {"reports_dir": "custom_reports"}}
    out = resolve_report_path(tmp_path, cfg, "audit.txt")

    assert out == tmp_path / "custom_reports" / "audit.txt"
    assert out.parent.is_dir()


@pytest.mark.integration
def test_resolve_report_path_supports_relative_and_absolute_override_dir(tmp_path: Path) -> None:
    """Verify resolve_report_path honors relative and absolute override_dir and create_dir=False."""
    rel_out = resolve_report_path(
        tmp_path,
        {},
        "rel.json",
        override_dir=Path("out/sub"),
        create_dir=False,
    )
    assert rel_out == tmp_path / "out" / "sub" / "rel.json"
    assert not rel_out.parent.exists()

    abs_dir = tmp_path / "abs_reports"
    abs_out = resolve_report_path(tmp_path, {}, "abs.json", override_dir=abs_dir)
    assert abs_out == abs_dir / "abs.json"
    assert abs_dir.is_dir()


@pytest.mark.unit
def test_expand_path_expands_env_vars(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify expand_path expands ${VAR} environment variables into a Path."""
    monkeypatch.setenv("GEN_DESK_DEV_ROOT", str(tmp_path))
    assert expand_path("${GEN_DESK_DEV_ROOT}/gen-desk") == tmp_path / "gen-desk"


@pytest.mark.unit
def test_resolve_workspace_root_expands_gen_desk_dev_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify resolve_workspace_root expands ${GEN_DESK_DEV_ROOT} in cfg_root."""
    dev_root = tmp_path / "dev"
    repo_dir = dev_root / "gen-desk"
    repo_dir.mkdir(parents=True)
    monkeypatch.setenv("GEN_DESK_DEV_ROOT", str(dev_root))

    assert resolve_workspace_root(cfg_root="${GEN_DESK_DEV_ROOT}/gen-desk") == repo_dir.resolve()


@pytest.mark.unit
def test_resolve_operational_dir_expands_gen_desk_local_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify resolve_operational_dir expands ${GEN_DESK_LOCAL_ROOT} in workspace entries."""
    local_root = tmp_path / "gen_desk_local"
    monkeypatch.setenv("GEN_DESK_LOCAL_ROOT", str(local_root))
    cfg = {"workspace": {"archive_dir": "${GEN_DESK_LOCAL_ROOT}/archive/gen-desk"}}

    assert (
        resolve_operational_dir(tmp_path, cfg, "archive_dir", "archive")
        == (local_root / "archive" / "gen-desk").resolve()
    )


# ==========================================================================
# GROUP 3: Edge Cases & Boundary Conditions
# Note: Blank/dot cfg_root fallbacks, None/blank keys, .git, and markerless dirs.
# ==========================================================================


@pytest.mark.regression
@pytest.mark.parametrize("bad_entry", [None, "", "   "])
def test_resolve_operational_dir_none_or_blank_key_falls_back_to_default(
    tmp_path: Path,
    bad_entry: str | None,
) -> None:
    """Verify None or blank/whitespace workspace key values fall back to default_rel."""
    cfg = {"workspace": {"logs_dir": bad_entry}}
    resolved = resolve_operational_dir(tmp_path, cfg, "logs_dir", "default_logs")
    assert resolved == (tmp_path / "default_logs").resolve()


@pytest.mark.regression
def test_resolve_workspace_root_dot_or_blank_triggers_marker_discovery(
    gdt_workspace: Path,
) -> None:
    """Verify '.' and blank cfg_root values fall through to upward marker discovery."""
    nested = gdt_workspace / "src" / "gen_desk_tools"
    assert resolve_workspace_root(cfg_root=".", start_dir=nested) == gdt_workspace.resolve()
    assert resolve_workspace_root(cfg_root=" ", start_dir=nested) == gdt_workspace.resolve()


@pytest.mark.regression
def test_resolve_workspace_root_git_marker_without_pyproject(tmp_path: Path) -> None:
    """Verify .git acts as a valid workspace root sentinel when pyproject.toml is absent."""
    repo = tmp_path / "git_only_repo"
    nested = repo / "a" / "b"
    nested.mkdir(parents=True)
    (repo / ".git").mkdir()

    assert resolve_workspace_root(start_dir=nested) == repo.resolve()


@pytest.mark.regression
def test_resolve_workspace_root_no_markers_falls_back_to_start_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify resolve_workspace_root returns the anchor directory when no markers exist."""
    isolated = tmp_path / "orphan_dir"
    isolated.mkdir()
    monkeypatch.chdir(isolated)

    assert resolve_workspace_root() == isolated.resolve()


# ==========================================================================
# GROUP 4: Error Handling & Validation Failures
# Note: Non-mapping workspace config, missing root path, and blank program name.
# ==========================================================================


@pytest.mark.regression
@pytest.mark.parametrize(
    "bad_workspace",
    [
        "invalid",
        None,
        ["not", "a", "mapping"],
        123,
        True,
    ],
)
def test_resolve_operational_dir_non_mapping_workspace_raises_value_error(
    tmp_path: Path,
    bad_workspace: Any,
) -> None:
    """Verify resolve_operational_dir raises ValueError when cfg['workspace'] is not a mapping."""
    cfg: dict[str, Any] = {"workspace": bad_workspace}

    with pytest.raises(ValueError, match="Config section 'workspace' must be a mapping"):
        resolve_operational_dir(tmp_path, cfg, "logs_dir", "logs")

    # Upfront validation must still reject a bad [workspace] section even when override_dir is set.
    with pytest.raises(ValueError, match="Config section 'workspace' must be a mapping"):
        resolve_operational_dir(
            tmp_path,
            cfg,
            "logs_dir",
            "logs",
            override_dir=tmp_path / "override_logs",
        )


@pytest.mark.regression
def test_resolve_workspace_root_missing_explicit_path_raises_file_not_found(
    tmp_path: Path,
) -> None:
    """Verify a nonexistent explicit cfg_root raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError, match="Configured workspace root does not exist"):
        resolve_workspace_root(cfg_root=tmp_path / "does_not_exist")


@pytest.mark.regression
def test_build_report_filename_blank_program_raises_value_error() -> None:
    """Verify build_report_filename rejects empty or whitespace-only program names."""
    with pytest.raises(ValueError, match="Report program name must not be empty"):
        build_report_filename(" ")
