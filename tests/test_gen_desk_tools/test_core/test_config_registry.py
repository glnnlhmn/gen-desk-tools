"""Path: tests/test_gen_desk_tools/test_core/test_config_registry.py

Multi-project registry discovery, overlay extraction, and root resolution tests.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from gen_desk_tools.core import config as core_config
from gen_desk_tools.core.config import (
    GDT_CONFIG_ENV_VAR,
    find_registry_file,
    load_gdt_config,
    resolve_project_root,
)

__version__ = "1.1.0+build.4"

# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: Registry overlay extraction without projects or default_project.
# ==========================================================================


@pytest.mark.unit
def test_extract_registry_overlay_handles_missing_projects_or_default(tmp_path: Path) -> None:
    """Verify registry files without [projects] or default_project return cleanly."""
    reg_no_projects = tmp_path / "no_projects.toml"
    reg_no_projects.write_text('[logging]\nlog_level = "DEBUG"\n', encoding="utf-8")
    overlay, proj_root = core_config._extract_registry_overlay(
        core_config._load_toml_file(reg_no_projects),
        project=None,
    )
    assert overlay == {"logging": {"log_level": "DEBUG"}}
    assert proj_root is None

    reg_no_default = tmp_path / "no_default.toml"
    reg_no_default.write_text('[projects.gen-desk]\nroot = "."\n', encoding="utf-8")
    overlay2, proj_root2 = core_config._extract_registry_overlay(
        core_config._load_toml_file(reg_no_default),
        project=None,
    )
    assert overlay2 == {}
    assert proj_root2 is None


# ==========================================================================
# GROUP 4: Error Handling & Validation Failures
# Note: Strict kebab-case project lookup (GAP-04/DEC-08), missing registry,
#       and conflicting --root / --project validation (GAP-01 / Issue #90).
# ==========================================================================


@pytest.mark.regression
@pytest.mark.parametrize("bad_project", ["gen_desk", "gen_desk_tools", "ghost", "GEN-DESK"])
def test_load_gdt_config_rejects_non_matching_or_snake_case_project_keys(
    tmp_path: Path,
    bad_project: str,
    write_gdt_registry: Callable[..., Path],
) -> None:
    """Verify snake_case and unknown project names raise KeyError against kebab-case registry."""
    reg = write_gdt_registry(
        tmp_path / "gen_desk_tools.toml",
        default_project="gen-desk",
        target_project_name="gen-desk",
        target_project_root=".",
        extra_toml='[projects.gen-desk-tools]\nroot = "."',
    )
    with pytest.raises(KeyError, match=f"Unknown project '{bad_project}'"):
        load_gdt_config(config_path=reg, project=bad_project)


@pytest.mark.regression
def test_load_gdt_config_missing_registry_raises_key_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify requesting an explicit project when no registry file exists raises KeyError."""
    monkeypatch.setattr(core_config, "find_registry_file", lambda start_dir=None: None)
    with pytest.raises(KeyError, match="no registry file was found"):
        load_gdt_config(project="gen-desk")


@pytest.mark.regression
def test_resolve_project_root_and_load_gdt_config_reject_conflicting_root_and_project(
    tmp_path: Path,
    write_gdt_registry: Callable[..., Path],
) -> None:
    """Verify conflicting root_dir and project raise ValueError in both core entrypoints."""
    proj_a, proj_b = tmp_path / "proj_a", tmp_path / "proj_b"
    proj_a.mkdir()
    proj_b.mkdir()

    reg = write_gdt_registry(
        tmp_path / "gen_desk_tools.toml",
        default_project="gen-desk",
        target_project_name="gen-desk",
        target_project_root=proj_a,
        extra_toml=f'[projects.gen-desk-tools]\nroot = "{proj_b.as_posix()}"\n',
    )

    with pytest.raises(ValueError, match="Conflicting --root .* and --project 'gen-desk-tools'"):
        resolve_project_root(root_dir=proj_a, project="gen-desk-tools", config_path=reg)

    with pytest.raises(ValueError, match="Conflicting --root .* and --project 'gen-desk-tools'"):
        load_gdt_config(root_dir=proj_a, project="gen-desk-tools", config_path=reg)


@pytest.mark.regression
def test_resolve_project_root_accepts_matching_root_and_project_or_unpinned_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    write_gdt_registry: Callable[..., Path],
) -> None:
    """Verify matching root_dir + project and root='.' projects resolve cleanly."""
    proj_a, proj_b = tmp_path / "proj_a", tmp_path / "proj_b"
    proj_a.mkdir()
    proj_b.mkdir()

    reg = write_gdt_registry(
        tmp_path / "gen_desk_tools.toml",
        default_project="gen-desk",
        target_project_name="gen-desk",
        target_project_root=proj_a,
        extra_toml='[projects.gen-desk-tools]\nroot = "."\n',
    )

    assert resolve_project_root(root_dir=proj_a, project="gen-desk", config_path=reg) == proj_a
    assert (
        resolve_project_root(root_dir=proj_b, project="gen-desk-tools", config_path=reg) == proj_b
    )

    cfg = load_gdt_config(root_dir=proj_a, project="gen-desk", config_path=reg)
    assert cfg["project"] == "gen-desk"

    # Registry without [projects] table falls back to workspace marker discovery
    bare_reg = tmp_path / "bare.toml"
    bare_reg.write_text('[logging]\nlog_level = "WARNING"\n', encoding="utf-8")
    (proj_b / "pyproject.toml").write_text("", encoding="utf-8")
    monkeypatch.delenv(GDT_CONFIG_ENV_VAR, raising=False)
    monkeypatch.setattr(core_config, "find_registry_file", lambda start_dir=None: None)
    monkeypatch.chdir(proj_b)
    assert resolve_project_root(config_path=bare_reg) == proj_b


# ==========================================================================
# GROUP 5: Filesystem, CLI & Integration
# Note: Registry discovery precedence, project overlays, and package fallback.
# ==========================================================================


@pytest.mark.integration
def test_find_registry_file_via_env_var_and_upward_walk(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify find_registry_file honors GDT_CONFIG, upward walk, and no-fallback None."""
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)

    monkeypatch.delenv(GDT_CONFIG_ENV_VAR, raising=False)
    assert find_registry_file(start_dir=nested, allow_package_fallback=False) is None

    reg = tmp_path / "gen_desk_tools.toml"
    reg.write_text('default_project = "gen-desk"\n', encoding="utf-8")
    assert find_registry_file(start_dir=nested, allow_package_fallback=False) == reg.resolve()

    env_reg = tmp_path / "custom_registry.toml"
    env_reg.write_text('default_project = "gen-desk-tools"\n', encoding="utf-8")
    monkeypatch.setenv(GDT_CONFIG_ENV_VAR, str(env_reg))
    assert find_registry_file(start_dir=nested) == env_reg.resolve()

    monkeypatch.setenv(GDT_CONFIG_ENV_VAR, str(tmp_path / "missing_reg.toml"))
    with pytest.raises(FileNotFoundError, match=GDT_CONFIG_ENV_VAR):
        find_registry_file(start_dir=nested)


@pytest.mark.integration
def test_load_gdt_config_registry_overrides_pyproject_and_selects_project(
    tmp_path: Path,
    write_gdt_registry: Callable[..., Path],
) -> None:
    """Verify registry project entry overrides repo pyproject.toml and wires download_dir."""
    proj_a = tmp_path / "proj_a"
    proj_a.mkdir()
    (proj_a / "pyproject.toml").write_text(
        '[tool.gen_desk_tools.workspace]\narchive_dir = "archive"\n'
        "[tool.gen_desk_tools.retention]\nmax_versions = 99\n",
        encoding="utf-8",
    )
    local_archive = tmp_path / "local_archive"
    local_dl = tmp_path / "local_dl"

    reg = write_gdt_registry(
        tmp_path / "gen_desk_tools.toml",
        default_project="gen-desk",
        download_dir=local_dl,
        target_project_name="gen-desk",
        target_project_root=proj_a,
        archive_dir=local_archive,
        extra_toml='[retention]\nmax_versions = 5\n[projects.gen-desk-tools]\nroot = "."',
    )

    cfg_default = load_gdt_config(config_path=reg)
    assert cfg_default["project"] == "gen-desk"
    assert cfg_default["retention"]["max_versions"] == 5
    assert cfg_default["workspace"]["archive_dir"] == local_archive.as_posix()
    assert cfg_default["workspace"]["download_dir"] == local_dl.as_posix()

    cfg_tools = load_gdt_config(root_dir=proj_a, config_path=reg, project="gen-desk-tools")
    assert cfg_tools["project"] == "gen-desk-tools"


@pytest.mark.integration
def test_resolve_project_root_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    write_gdt_registry: Callable[..., Path],
) -> None:
    """Verify resolve_project_root follows --root > --project registry > marker discovery."""
    proj_a, proj_b = tmp_path / "proj_a", tmp_path / "proj_b"
    proj_a.mkdir()
    proj_b.mkdir()
    (proj_b / "pyproject.toml").write_text("", encoding="utf-8")

    reg = write_gdt_registry(
        tmp_path / "gen_desk_tools.toml",
        default_project="gen-desk",
        target_project_name="gen-desk",
        target_project_root=proj_a,
        extra_toml='[projects.gen-desk-tools]\nroot = "."',
    )
    assert resolve_project_root(root_dir=proj_b, config_path=reg) == proj_b
    assert resolve_project_root(root_dir=proj_a, project="gen-desk", config_path=reg) == proj_a
    assert resolve_project_root(project="gen-desk", config_path=reg) == proj_a

    monkeypatch.chdir(proj_b)
    assert resolve_project_root(project="gen-desk-tools", config_path=reg) == proj_b

    monkeypatch.setattr(core_config, "find_registry_file", lambda start_dir=None: None)
    assert resolve_project_root() == proj_b


@pytest.mark.integration
def test_find_registry_package_fallback_and_discovered_registry_load(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    write_gdt_registry: Callable[..., Path],
) -> None:
    """Verify package-root fallback discovery (found and missing) and implicit registry loading."""
    monkeypatch.delenv(GDT_CONFIG_ENV_VAR, raising=False)
    fake_pkg = tmp_path / "repo" / "src" / "gen_desk_tools" / "core" / "config.py"
    fake_pkg.parent.mkdir(parents=True)
    fake_pkg.write_text("", encoding="utf-8")
    fake_reg = write_gdt_registry(
        tmp_path / "repo" / "gen_desk_tools.toml",
        default_project="gen-desk",
        target_project_name="gen-desk",
        target_project_root=".",
    )
    isolated = tmp_path / "elsewhere"
    isolated.mkdir()

    monkeypatch.setattr(core_config, "__file__", str(fake_pkg))
    assert find_registry_file(start_dir=isolated) == fake_reg.resolve()
    assert load_gdt_config(root_dir=isolated, project="gen-desk")["project"] == "gen-desk"

    # Also verify hermetic local registry inside root_dir when project=None
    assert load_gdt_config(root_dir=tmp_path / "repo")["project"] == "gen-desk"

    fake_reg.unlink()
    assert find_registry_file(start_dir=isolated) is None
