"""Path: tests/test_gen_desk_tools/test_script_importer/test_intake_config.py

Unit and regression tests for gsi intake registry discovery and download-dir resolution.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from gen_desk_tools.core import config as core_config
from gen_desk_tools.script_importer import intake as intake_mod
from gen_desk_tools.script_importer.intake import run_intake

__version__ = "1.1.0+build.3"

# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: TOML default_project selection, registry discovery, download_dir resolution.
# ==========================================================================


@pytest.mark.unit
def test_run_intake_uses_toml_default_project_when_omitted(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    write_registry: Callable[..., Path],
) -> None:
    """Verify run_intake resolves default_project from gen_desk_tools.toml when project is None."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    custom_default_root = tmp_path / "projects" / "custom_default"
    custom_default_root.mkdir(parents=True)

    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=shared_downloads,
        target_project_name="custom_default",
        target_project_root=custom_default_root,
        archive_dir=tmp_path / "out_archive",
        logs_dir=tmp_path / "out_logs",
        default_project="custom_default",
    )

    staged = shared_downloads / "staged.py"
    staged.write_text('"""Path: src/custom_default/staged.py"""\nREADY = True\n', encoding="utf-8")

    code = run_intake(config_path=registry)

    dest = custom_default_root / "src" / "custom_default" / "staged.py"
    assert code == 0
    assert dest.is_file()
    assert not staged.exists()
    assert "-> src/custom_default/staged.py" in capsys.readouterr().out


@pytest.mark.unit
def test_registry_discovery_env_root_and_fallback_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    write_registry: Callable[..., Path],
) -> None:
    """Verify GDT_CONFIG, root_dir registry, empty default_project, and fallback paths."""
    target_project = tmp_path / "target_proj"
    target_project.mkdir(parents=True)
    shared_downloads = tmp_path / "env_downloads"
    shared_downloads.mkdir(parents=True)
    registry = write_registry(
        target_project / "gen_desk_tools.toml",
        download_dir=shared_downloads,
        target_project_name="target_proj",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
        default_project="",
    )

    monkeypatch.setenv("GDT_CONFIG", str(registry))
    assert run_intake(root_dir=target_project, project="target_proj") == 0

    monkeypatch.delenv("GDT_CONFIG", raising=False)
    monkeypatch.setattr(core_config, "find_registry_file", lambda **_kw: None)
    monkeypatch.setattr(intake_mod, "resolve_workspace_root", lambda **_kw: tmp_path)
    (tmp_path / "gen_desk_tools.toml").write_text("", encoding="utf-8")
    (target_project / "download").mkdir(parents=True)
    assert run_intake(root_dir=target_project) == 0


@pytest.mark.unit
def test_run_intake_handles_no_registry_file_found(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify run_intake proceeds cleanly when resolve_registry_path returns None."""
    target_project = tmp_path / "no_registry_proj"
    target_project.mkdir(parents=True)
    (target_project / "download").mkdir(parents=True)
    monkeypatch.delenv("GDT_CONFIG", raising=False)
    monkeypatch.setattr(intake_mod, "resolve_registry_path", lambda **_kw: None)
    monkeypatch.setattr(intake_mod, "resolve_workspace_root", lambda **_kw: target_project)

    assert run_intake(root_dir=target_project) == 0


@pytest.mark.unit
def test_shared_download_dir_registry_and_non_dict_branches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify shared download dir resolution across registry sections and fallback branches."""
    target_root = tmp_path / "proj"
    target_root.mkdir(parents=True)
    reg_dl = tmp_path / "reg_dl"
    reg_dl.mkdir(parents=True)

    assert core_config.resolve_default_project(None) == core_config.DEFAULT_PROJECT_NAME

    cfg_non_dict: dict[str, Any] = {
        "script_importer": "invalid",
        "workspace": {"download_dir": "download"},
    }
    reg_data_si: dict[str, Any] = {"script_importer": {"download_dir": str(reg_dl)}}
    resolved_si = intake_mod._resolve_shared_download_dir(
        target_root, cfg_non_dict, None, reg_data_si
    )
    assert resolved_si == reg_dl.resolve()

    reg_data_ws: dict[str, Any] = {"workspace": {"download_dir": str(reg_dl)}}
    resolved_ws = intake_mod._resolve_shared_download_dir(
        target_root, cfg_non_dict, None, reg_data_ws
    )
    assert resolved_ws == reg_dl.resolve()

    pkg_anchor = tmp_path / "pkg_anchor"
    pkg_anchor.mkdir(parents=True)
    (pkg_anchor / "gen_desk_tools.toml").write_text("", encoding="utf-8")
    (pkg_anchor / "download").mkdir(parents=True)
    monkeypatch.setattr(intake_mod, "resolve_workspace_root", lambda **_kw: pkg_anchor)
    resolved_default = intake_mod._resolve_shared_download_dir(
        target_root,
        {"workspace": {"download_dir": "download"}},
        None,
        {},
    )
    assert resolved_default == (pkg_anchor / "download").resolve()


@pytest.mark.unit
def test_registry_fallthrough_and_workspace_download_dir_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify registry fallthrough to find_registry_file and workspace download_dir fallback."""
    empty_root = tmp_path / "no_local_registry"
    empty_root.mkdir(parents=True)
    monkeypatch.delenv("GDT_CONFIG", raising=False)
    monkeypatch.setattr(core_config, "find_registry_file", lambda **_kw: None)
    assert core_config.resolve_registry_path(root_dir=empty_root, config_path=None) is None
    assert core_config.resolve_registry_path(root_dir=None, config_path=None) is None

    monkeypatch.setattr(intake_mod, "resolve_workspace_root", lambda **_kw: empty_root)
    custom_ws_dl = tmp_path / "custom_ws_dl"
    custom_ws_dl.mkdir(parents=True)

    resolved_ws_cfg = intake_mod._resolve_shared_download_dir(
        empty_root,
        {"workspace": {"download_dir": str(custom_ws_dl)}},
        None,
        {},
    )
    assert resolved_ws_cfg == custom_ws_dl.resolve()

    resolved_fallback = intake_mod._resolve_shared_download_dir(
        empty_root,
        {"workspace": {"download_dir": "download"}},
        None,
        {"default_project": "gen-desk"},
    )
    assert resolved_fallback == (empty_root / "download").resolve()


# ==========================================================================
# GROUP 4: Error Handling & Validation Failures
# Note: Conflicting roots and missing env/explicit config files.
# ==========================================================================


@pytest.mark.regression
def test_run_intake_rejects_conflicting_root_and_project(tmp_path: Path) -> None:
    """Verify run_intake fails cleanly when --root and --project resolve to different roots."""
    root_a = tmp_path / "root_a"
    root_b = tmp_path / "root_b"
    root_a.mkdir()
    root_b.mkdir()
    registry = tmp_path / "gen_desk_tools.toml"
    registry.write_text(
        f'[projects.proj_b]\nroot = "{root_b.as_posix()}"\n',
        encoding="utf-8",
    )

    code = run_intake(root_dir=root_a, project="proj_b", config_path=registry)

    assert code == 1


@pytest.mark.regression
def test_run_intake_rejects_missing_env_or_explicit_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify run_intake returns 1 when GDT_CONFIG or config_path does not exist."""
    monkeypatch.setenv("GDT_CONFIG", str(tmp_path / "missing_env.toml"))
    assert run_intake(root_dir=tmp_path) == 1

    monkeypatch.delenv("GDT_CONFIG", raising=False)
    assert run_intake(config_path=tmp_path / "missing_explicit.toml") == 1
