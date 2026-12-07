"""Path: tests/test_gen_desk_tools/test_core/test_config.py

Unit, regression, and integration tests for gen_desk_tools.core.config.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from gen_desk_tools.core import config as core_config
from gen_desk_tools.core.config import (
    DEFAULT_GDT_CONFIG,
    GDT_CONFIG_ENV_VAR,
    deep_merge,
    find_registry_file,
    load_gdt_config,
    resolve_project_root,
)

__version__ = "1.0.1+build.2"

# ==========================================================================
# GROUP 1: Smoke & Primary Entrypoints
# Note: End-to-end layered TOML loading across all precedence tiers.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.integration
def test_load_gdt_config_applies_full_four_layer_precedence(gdt_workspace: Path) -> None:
    """Verify defaults < pyproject.toml < gda_conf.toml < explicit --config precedence."""
    # Arrange: populate all three on-disk TOML layers with overlapping keys
    (gdt_workspace / "pyproject.toml").write_text(
        '[tool.gen_desk_tools.logging]\nlog_level = "WARNING"\n'
        "[tool.gen_desk_tools.retention]\nmax_versions = 7\nmax_age_days = 60\n",
        encoding="utf-8",
    )
    (gdt_workspace / "gda_conf.toml").write_text(
        '[logging]\nlog_level = "ERROR"\n[retention]\nmax_versions = 10\n',
        encoding="utf-8",
    )
    explicit_cfg = gdt_workspace / "cli_override.toml"
    explicit_cfg.write_text('[logging]\nlog_level = "DEBUG"\n', encoding="utf-8")

    # Act
    cfg = load_gdt_config(root_dir=gdt_workspace, config_path=explicit_cfg)

    # Assert: each key reflects its highest-precedence layer while preserving sibling defaults
    assert cfg["logging"]["log_level"] == "DEBUG"
    assert cfg["retention"]["max_versions"] == 10
    assert cfg["retention"]["max_age_days"] == 60
    assert cfg["workspace"]["archive_dir"] == "archive"


# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: Pure in-memory deep_merge behavior and immutability guarantees.
# ==========================================================================


@pytest.mark.unit
def test_deep_merge_recursively_merges_nested_dicts_without_mutating_inputs() -> None:
    """Verify deep_merge preserves sibling keys and leaves base and override untouched."""
    base = {"a": {"x": 1, "y": 2}, "items": [1, 2]}
    override = {"a": {"y": 99, "z": 3}, "items": [3]}

    merged = deep_merge(base, override)

    assert merged == {"a": {"x": 1, "y": 99, "z": 3}, "items": [3]}
    assert base == {"a": {"x": 1, "y": 2}, "items": [1, 2]}
    assert override == {"a": {"y": 99, "z": 3}, "items": [3]}


@pytest.mark.unit
def test_deep_merge_replaces_dict_with_scalar_and_vice_versa() -> None:
    """Verify deep_merge replaces values wholesale when types differ between layers."""
    base = {"section": {"nested": True}, "flag": "off"}
    override = {"section": "disabled", "flag": {"enabled": True}}

    merged = deep_merge(base, override)

    assert merged == {"section": "disabled", "flag": {"enabled": True}}


# ==========================================================================
# GROUP 3: Edge Cases & Boundary Conditions
# Note: Missing TOML files, missing [tool.gen_desk_tools], and auto-discovered root.
# ==========================================================================


@pytest.mark.regression
def test_load_gdt_config_empty_directory_returns_default_copy(tmp_path: Path) -> None:
    """Verify load_gdt_config returns a fresh copy of DEFAULT_GDT_CONFIG when no files exist."""
    cfg = load_gdt_config(root_dir=tmp_path)

    assert cfg == DEFAULT_GDT_CONFIG
    assert cfg is not DEFAULT_GDT_CONFIG


@pytest.mark.regression
def test_load_gdt_config_ignores_non_dict_tool_section(gdt_workspace: Path) -> None:
    """Verify a non-table [tool.gen_desk_tools] value in pyproject.toml is safely ignored."""
    (gdt_workspace / "pyproject.toml").write_text(
        '[tool]\ngen_desk_tools = "not-a-table"\n',
        encoding="utf-8",
    )

    cfg = load_gdt_config(root_dir=gdt_workspace)
    assert cfg["retention"]["max_versions"] == DEFAULT_GDT_CONFIG["retention"]["max_versions"]


@pytest.mark.regression
def test_load_gdt_config_auto_resolves_root_when_omitted(
    gdt_workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify load_gdt_config discovers the workspace root automatically when no registry exists."""
    (gdt_workspace / "gda_conf.toml").write_text(
        "[retention]\nmax_versions = 12\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(core_config, "find_registry_file", lambda start_dir=None: None)
    monkeypatch.chdir(gdt_workspace / "src" / "gen_desk_tools")

    cfg = load_gdt_config()
    assert cfg["retention"]["max_versions"] == 12


# ==========================================================================
# GROUP 4: Multi-Project Registry & Root Resolution
# Note: find_registry_file, GDT_CONFIG, project selection, and precedence.
# ==========================================================================


@pytest.mark.integration
def test_find_registry_file_via_env_var_and_upward_walk(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify find_registry_file honors GDT_CONFIG, upward walk, and no-fallback None."""
    nested = tmp_path / "a" / "b"
    nested.mkdir(parents=True)

    # No registry anywhere when package fallback is disabled
    monkeypatch.delenv(GDT_CONFIG_ENV_VAR, raising=False)
    assert find_registry_file(start_dir=nested, allow_package_fallback=False) is None

    # Upward walk finds gen_desk_tools.toml in parent directory
    reg = tmp_path / "gen_desk_tools.toml"
    reg.write_text('default_project = "alpha"\n', encoding="utf-8")
    assert find_registry_file(start_dir=nested, allow_package_fallback=False) == reg.resolve()

    # GDT_CONFIG takes precedence over upward walk
    env_reg = tmp_path / "custom_registry.toml"
    env_reg.write_text('default_project = "beta"\n', encoding="utf-8")
    monkeypatch.setenv(GDT_CONFIG_ENV_VAR, str(env_reg))
    assert find_registry_file(start_dir=nested) == env_reg.resolve()

    # Missing GDT_CONFIG raises FileNotFoundError
    monkeypatch.setenv(GDT_CONFIG_ENV_VAR, str(tmp_path / "missing_reg.toml"))
    with pytest.raises(FileNotFoundError, match=GDT_CONFIG_ENV_VAR):
        find_registry_file(start_dir=nested)


@pytest.mark.integration
def test_load_gdt_config_registry_overrides_pyproject_and_selects_project(
    tmp_path: Path,
) -> None:
    """Verify registry project entry overrides repo pyproject.toml and wires download_dir."""
    proj_a = tmp_path / "proj_a"
    proj_a.mkdir()
    (proj_a / "pyproject.toml").write_text(
        '[tool.gen_desk_tools.workspace]\narchive_dir = "archive"\n'
        "[tool.gen_desk_tools.retention]\nmax_versions = 99\n",
        encoding="utf-8",
    )
    local_archive = (tmp_path / "local_archive").as_posix()
    local_dl = (tmp_path / "local_dl").as_posix()

    reg = tmp_path / "gen_desk_tools.toml"
    reg.write_text(
        'default_project = "alpha"\n'
        "[retention]\nmax_versions = 5\n"
        f'[script_importer]\ndownload_dir = "{local_dl}"\n'
        "[projects.alpha]\n"
        f'root = "{proj_a.as_posix()}"\n'
        "[projects.alpha.workspace]\n"
        f'archive_dir = "{local_archive}"\n'
        "[projects.beta]\n"
        'root = "."\n',
        encoding="utf-8",
    )

    cfg_alpha = load_gdt_config(config_path=reg)
    assert cfg_alpha["project"] == "alpha"
    assert cfg_alpha["retention"]["max_versions"] == 5
    assert cfg_alpha["workspace"]["archive_dir"] == local_archive
    assert cfg_alpha["workspace"]["download_dir"] == local_dl

    # Project with root = "." does not override workspace.root
    cfg_beta = load_gdt_config(root_dir=proj_a, config_path=reg, project="beta")
    assert cfg_beta["project"] == "beta"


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
    reg_no_default.write_text('[projects.alpha]\nroot = "."\n', encoding="utf-8")
    overlay2, proj_root2 = core_config._extract_registry_overlay(
        core_config._load_toml_file(reg_no_default),
        project=None,
    )
    assert overlay2 == {}
    assert proj_root2 is None


@pytest.mark.integration
def test_resolve_project_root_precedence(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify resolve_project_root follows --root > --project registry > marker discovery."""
    proj_a = tmp_path / "proj_a"
    proj_a.mkdir()
    proj_b = tmp_path / "proj_b"
    proj_b.mkdir()
    (proj_b / "pyproject.toml").write_text("", encoding="utf-8")

    reg = tmp_path / "gen_desk_tools.toml"
    reg.write_text(
        'default_project = "alpha"\n'
        f'[projects.alpha]\nroot = "{proj_a.as_posix()}"\n'
        '[projects.beta]\nroot = "."\n',
        encoding="utf-8",
    )

    # 1. Explicit root_dir always wins
    assert resolve_project_root(root_dir=proj_b, project="alpha", config_path=reg) == proj_b

    # 2. Registry project root resolves when root_dir is omitted
    assert resolve_project_root(project="alpha", config_path=reg) == proj_a

    # 3. Registry project without explicit root falls back to upward marker discovery
    monkeypatch.chdir(proj_b)
    assert resolve_project_root(project="beta", config_path=reg) == proj_b

    # 4. No registry falls back to upward marker discovery
    monkeypatch.setattr(core_config, "find_registry_file", lambda start_dir=None: None)
    assert resolve_project_root() == proj_b


# ==========================================================================
# GROUP 5: Error Handling & Validation Failures
# Note: Missing explicit --config file, unknown project, and missing registry.
# ==========================================================================


@pytest.mark.regression
def test_load_gdt_config_missing_explicit_config_raises_file_not_found(
    gdt_workspace: Path,
) -> None:
    """Verify a nonexistent explicit config_path raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError, match="Explicit config file not found"):
        load_gdt_config(root_dir=gdt_workspace, config_path=gdt_workspace / "missing.toml")


@pytest.mark.regression
def test_load_gdt_config_unknown_project_and_missing_registry_raise_key_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify unknown project names and missing registries raise KeyError."""
    reg = tmp_path / "gen_desk_tools.toml"
    reg.write_text('[projects.alpha]\nroot = "."\n', encoding="utf-8")

    with pytest.raises(KeyError, match="Unknown project 'ghost'"):
        load_gdt_config(config_path=reg, project="ghost")

    monkeypatch.setattr(core_config, "find_registry_file", lambda start_dir=None: None)
    with pytest.raises(KeyError, match="no registry file was found"):
        load_gdt_config(project="alpha")


@pytest.mark.integration
def test_find_registry_package_fallback_and_discovered_registry_load(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify package-root fallback discovery (found and missing) and implicit registry loading."""
    monkeypatch.delenv(GDT_CONFIG_ENV_VAR, raising=False)

    # 1. Package-root fallback finds gen_desk_tools.toml when present
    fake_pkg = tmp_path / "repo" / "src" / "gen_desk_tools" / "core" / "config.py"
    fake_pkg.parent.mkdir(parents=True)
    fake_pkg.write_text("", encoding="utf-8")
    fake_reg = tmp_path / "repo" / "gen_desk_tools.toml"
    fake_reg.write_text(
        'default_project = "alpha"\n[projects.alpha]\nroot = "."\n',
        encoding="utf-8",
    )
    isolated = tmp_path / "elsewhere"
    isolated.mkdir()

    monkeypatch.setattr(core_config, "__file__", str(fake_pkg))
    assert find_registry_file(start_dir=isolated) == fake_reg.resolve()

    # 2. Implicit registry discovery loads and merges without explicit config_path
    cfg = load_gdt_config(root_dir=isolated, project="alpha")
    assert cfg["project"] == "alpha"

    # 3. Package-root fallback returns None when package-root registry does not exist
    fake_reg.unlink()
    assert find_registry_file(start_dir=isolated) is None
