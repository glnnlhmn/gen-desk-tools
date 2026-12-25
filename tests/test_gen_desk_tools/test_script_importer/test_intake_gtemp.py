"""Path: tests/test_gen_desk_tools/test_script_importer/test_intake_gtemp.py

Unit and integration tests for gtemp/ scratch routing and auto-overwrite in gsi.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path

import pytest

from gen_desk_tools.script_importer import intake as intake_mod
from gen_desk_tools.script_importer.intake import run_intake

__version__ = "1.0.0+build.5"

# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: gtemp_dir resolution precedence, bare gtemp path, and explicit --root.
# ==========================================================================


@pytest.mark.unit
def test_resolve_gtemp_dir_prefers_explicit_root_over_config(tmp_path: Path) -> None:
    """Verify explicit --root anchors gtemp/ under that root instead of configured gtemp_dir."""
    explicit_root = tmp_path / "explicit_repo"
    cfg = {"workspace": {"gtemp_dir": str(tmp_path / "configured_gtemp")}}

    assert (
        intake_mod._resolve_gtemp_dir(cfg, explicit_root=explicit_root)
        == (explicit_root / "gtemp").resolve()
    )


@pytest.mark.unit
def test_resolve_gtemp_dir_uses_configured_or_default_or_tempfile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify configured gtemp_dir, default C:/gen_desk_local/gtemp, and tempfile fallback."""
    custom_gtemp = tmp_path / "custom_gtemp"
    assert (
        intake_mod._resolve_gtemp_dir({"workspace": {"gtemp_dir": str(custom_gtemp)}}, None)
        == custom_gtemp.resolve()
    )

    monkeypatch.delenv("GEN_DESK_LOCAL_ROOT", raising=False)
    missing_parent = tmp_path / "nonexistent_parent" / "gtemp"
    monkeypatch.setattr(intake_mod, "DEFAULT_GTEMP_DIR", missing_parent)
    assert (
        intake_mod._resolve_gtemp_dir({"workspace": {"gtemp_dir": "gtemp"}}, None)
        == Path(tempfile.gettempdir()).resolve()
    )

    existing_parent = tmp_path / "existing_parent"
    existing_parent.mkdir()
    default_gtemp = existing_parent / "gtemp"
    monkeypatch.setattr(intake_mod, "DEFAULT_GTEMP_DIR", default_gtemp)
    assert (
        intake_mod._resolve_gtemp_dir({"workspace": {"gtemp_dir": "gtemp"}}, None)
        == default_gtemp.resolve()
    )


@pytest.mark.unit
def test_reroute_gtemp_destination_returns_gtemp_dir_for_bare_gtemp(tmp_path: Path) -> None:
    """Verify a bare gtemp destination resolves directly to gtemp_dir."""
    gtemp_dir = (tmp_path / "local_gtemp").resolve()
    dest, is_gtemp = intake_mod._reroute_gtemp_destination(
        tmp_path / "gtemp",
        tmp_path,
        gtemp_dir,
    )

    assert dest == gtemp_dir
    assert is_gtemp is True


@pytest.mark.unit
def test_resolve_gtemp_dir_expands_env_vars_in_config_value(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify workspace.gtemp_dir expands ${GEN_DESK_LOCAL_ROOT} before resolving."""
    local_root = tmp_path / "local_hub"
    monkeypatch.setenv("GEN_DESK_LOCAL_ROOT", str(local_root))

    resolved = intake_mod._resolve_gtemp_dir(
        {"workspace": {"gtemp_dir": "${GEN_DESK_LOCAL_ROOT}/gtemp"}},
        None,
    )
    assert resolved == (local_root / "gtemp").resolve()


@pytest.mark.unit
def test_resolve_gtemp_dir_falls_back_to_gen_desk_local_root_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify GEN_DESK_LOCAL_ROOT/gtemp is used when workspace.gtemp_dir is unset or 'gtemp'."""
    local_root = tmp_path / "env_local_hub"
    monkeypatch.setenv("GEN_DESK_LOCAL_ROOT", str(local_root))

    assert (
        intake_mod._resolve_gtemp_dir({"workspace": {"gtemp_dir": "gtemp"}}, None)
        == (local_root / "gtemp").resolve()
    )
    assert intake_mod._resolve_gtemp_dir({}, None) == (local_root / "gtemp").resolve()


# ==========================================================================
# GROUP 5: Filesystem, CLI & Integration
# Note: gtemp/ routing skips Safe Backups and auto-overwrites without prompts.
# ==========================================================================


@pytest.mark.integration
def test_run_intake_routes_gtemp_and_overwrites_without_backup(
    tmp_path: Path,
    write_registry: Callable[..., Path],
) -> None:
    """Verify gtemp/ files route to gtemp_dir, overwrite silently, and create no .bk backups."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "projects" / "gen_desk"
    target_project.mkdir(parents=True)
    archive_dir = tmp_path / "out_archive"
    custom_gtemp = tmp_path / "local_gtemp"
    custom_gtemp.mkdir(parents=True)

    existing = custom_gtemp / "verify.py"
    existing.write_text('"""Path: gtemp/verify.py"""\nOLD = True\n', encoding="utf-8")

    staged = shared_downloads / "verify.py"
    staged.write_text('"""Path: gtemp/verify.py"""\nNEW = True\n', encoding="utf-8")

    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=shared_downloads,
        target_project_name="gen_desk",
        target_project_root=target_project,
        archive_dir=archive_dir,
        logs_dir=tmp_path / "out_logs",
        default_project="gen_desk",
    )
    header = "[projects.gen_desk.workspace]"
    toml_text = registry.read_text(encoding="utf-8")
    gtemp_line = f'gtemp_dir = "{custom_gtemp.as_posix()}"'
    if header in toml_text:
        toml_text = toml_text.replace(header, f"{header}\n{gtemp_line}", 1)
    else:
        toml_text += f"\n{header}\n{gtemp_line}\n"
    registry.write_text(toml_text, encoding="utf-8")

    code = run_intake(project="gen_desk", config_path=registry, force=False, no_prompts=True)

    assert code == 0
    assert existing.read_text(encoding="utf-8") == '"""Path: gtemp/verify.py"""\nNEW = True\n'
    assert not staged.exists()
    assert not (target_project / "gtemp" / "verify.py").exists()
    assert not list(archive_dir.rglob("*.bk")) if archive_dir.exists() else True
