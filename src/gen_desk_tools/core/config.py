"""Path: src/gen_desk_tools/core/config.py

Layered TOML configuration and multi-project registry loader for GenDesk Tools (GDT).

Operational Role:
    Resolves runtime settings across five precedence layers (built-in defaults,
    target-repo pyproject.toml [tool.gen_desk_tools], optional root gda_conf.toml,
    multi-project gen_desk_tools.toml registry, and explicit CLI --config override)
    without mutating baseline dictionaries.

Functions:
    deep_merge: Recursively merge two configuration dictionaries without mutation.
    find_registry_file: Locate gen_desk_tools.toml via GDT_CONFIG, upward walk, or repo root.
    resolve_registry_path: Resolve active registry path across env, explicit config, root, or walk.
    resolve_default_project: Read default_project from registry data with DEFAULT_PROJECT_NAME fallback.
    list_registered_projects: Return sorted project keys from the active registry file.
    resolve_project_root: Resolve the active workspace root from --root, --project, or registry.
    load_gdt_config: Load and merge GenDesk Tools settings across all active layers.
"""

from __future__ import annotations

import copy
import os
import tomllib
from pathlib import Path
from typing import Any

from gen_desk_tools.core.workspace import resolve_workspace_root

__version__ = "1.1.0+build.3"

__all__ = [
    "DEFAULT_GDT_CONFIG",
    "DEFAULT_PROJECT_NAME",
    "GDT_CONFIG_ENV_VAR",
    "GDT_REGISTRY_FILENAME",
    "deep_merge",
    "find_registry_file",
    "list_registered_projects",
    "load_gdt_config",
    "resolve_default_project",
    "resolve_project_root",
    "resolve_registry_path",
]

GDT_REGISTRY_FILENAME = "gen_desk_tools.toml"
GDT_CONFIG_ENV_VAR = "GDT_CONFIG"
DEFAULT_PROJECT_NAME = "gen-desk"

_GLOBAL_REGISTRY_SECTIONS: tuple[str, ...] = ("logging", "retention", "script_importer")

DEFAULT_GDT_CONFIG: dict[str, Any] = {
    "workspace": {
        "root": ".",
        "download_dir": "download",
        "archive_dir": "archive",
        "logs_dir": "logs",
        "reports_dir": "reports",
        "gtemp_dir": "gtemp",
    },
    "logging": {
        "log_level": "INFO",
    },
    "code_domains": {
        "protected_domains": ["src", "tests", "schemas", "data/setup"],
    },
    "backup_routing": {
        "src/gda": "backups_gda",
        "tests/test_gda": "backups_gda",
        "src/gen_desk_tools": "backups_gen_desk_tools",
        "tests/test_gen_desk_tools": "backups_gen_desk_tools",
        "src/gen_desk": "backups_gen_desk",
        "tests/test_gen_desk": "backups_gen_desk",
        "src/cli": "backups_cli",
        "tests/test_cli": "backups_cli",
        "src/system": "backups_system",
        "tests/test_system": "backups_system",
        "schemas": "backups_schemas",
        "data/setup": "backups_data_setup",
        "default": "backups_gen_desk_tools",
    },
    "retention": {
        "max_versions": 5,
        "max_age_days": 90,
    },
}


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge override onto base, returning a new deep-copied dictionary."""
    merged: dict[str, Any] = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _load_toml_file(path: Path) -> dict[str, Any]:
    """Read and parse a TOML file from disk in binary mode."""
    with path.open("rb") as handle:
        data: dict[str, Any] = tomllib.load(handle)
        return data


def _load_explicit_config(config_path: Path | None) -> dict[str, Any] | None:
    """Load an explicit --config TOML file, raising FileNotFoundError if missing."""
    if config_path is None:
        return None
    resolved_cfg = config_path.resolve()
    if not resolved_cfg.is_file():
        raise FileNotFoundError(f"Explicit config file not found: {resolved_cfg}")
    return _load_toml_file(resolved_cfg)


def find_registry_file(
    start_dir: Path | None = None,
    *,
    allow_package_fallback: bool = True,
) -> Path | None:
    """Locate gen_desk_tools.toml via GDT_CONFIG, upward walk, or package repo root.

    Raises:
        FileNotFoundError: If GDT_CONFIG is set but points to a nonexistent file.
    """
    env_path = os.environ.get(GDT_CONFIG_ENV_VAR, "").strip()
    if env_path:
        candidate = Path(env_path).resolve()
        if not candidate.is_file():
            raise FileNotFoundError(f"{GDT_CONFIG_ENV_VAR} file not found: {candidate}")
        return candidate

    anchor = (start_dir or Path.cwd()).resolve()
    for directory in (anchor, *anchor.parents):
        candidate = directory / GDT_REGISTRY_FILENAME
        if candidate.is_file():
            return candidate

    if allow_package_fallback:
        package_repo_candidate = Path(__file__).resolve().parents[3] / GDT_REGISTRY_FILENAME
        if package_repo_candidate.is_file():
            return package_repo_candidate

    return None


def resolve_registry_path(
    *,
    root_dir: Path | None = None,
    config_path: Path | None = None,
) -> Path | None:
    """Locate the active registry TOML from GDT_CONFIG, config_path, root_dir, or walk.

    Raises:
        FileNotFoundError: If GDT_CONFIG or config_path points to a nonexistent file.
    """
    env_cfg = os.environ.get(GDT_CONFIG_ENV_VAR, "").strip()
    if env_cfg:
        candidate = Path(env_cfg).resolve()
        if not candidate.is_file():
            raise FileNotFoundError(f"{GDT_CONFIG_ENV_VAR} file not found: {candidate}")
        return candidate

    if config_path is not None:
        resolved_cfg = config_path.resolve()
        if not resolved_cfg.is_file():
            raise FileNotFoundError(f"Explicit config file not found: {resolved_cfg}")
        return resolved_cfg

    if root_dir is not None:
        local_registry = root_dir.resolve() / GDT_REGISTRY_FILENAME
        if local_registry.is_file():
            return local_registry

    return find_registry_file(start_dir=root_dir)


def resolve_default_project(registry_data: dict[str, Any] | None) -> str:
    """Read default_project from registry data, falling back to DEFAULT_PROJECT_NAME."""
    if not registry_data:
        return DEFAULT_PROJECT_NAME
    raw_default = str(registry_data.get("default_project", "")).strip()
    return raw_default if raw_default else DEFAULT_PROJECT_NAME


def list_registered_projects(
    config_path: Path | None = None,
    start_dir: Path | None = None,
) -> tuple[str, ...]:
    """Return sorted registered project keys from the active gen_desk_tools.toml."""
    explicit_data = _load_explicit_config(config_path)
    if explicit_data is not None:
        data = explicit_data
    else:
        registry_path = find_registry_file(start_dir=start_dir)
        data = _load_toml_file(registry_path) if registry_path is not None else {}

    projects = data.get("projects")
    if not isinstance(projects, dict):
        return ()
    return tuple(sorted(str(key) for key in projects))


def _extract_global_sections(registry: dict[str, Any]) -> dict[str, Any]:
    """Extract top-level global sections shared across all registered projects."""
    overlay: dict[str, Any] = {}
    for section in _GLOBAL_REGISTRY_SECTIONS:
        if isinstance(registry.get(section), dict):
            overlay = deep_merge(overlay, {section: registry[section]})
    return overlay


def _select_project_entry(
    registry: dict[str, Any],
    projects: dict[str, Any],
    project: str | None,
) -> tuple[str, dict[str, Any]] | None:
    """Resolve and validate the selected project entry from the registry table.

    Enforces exact project key matching (kebab-case registry convention) without
    silently aliasing snake_case names.

    Raises:
        KeyError: If the requested or default project is missing or not a table.
    """
    selected = project or str(registry.get("default_project", "")).strip() or None
    if selected is None:
        return None

    entry = projects.get(selected)
    if not isinstance(entry, dict):
        available = ", ".join(sorted(projects))
        raise KeyError(f"Unknown project '{selected}'. Available projects: {available}")

    return selected, copy.deepcopy(entry)


def _apply_project_overlay(
    overlay: dict[str, Any],
    selected: str,
    proj_cfg: dict[str, Any],
) -> tuple[dict[str, Any], str | None]:
    """Merge a project table into the global overlay and extract its root path."""
    proj_root_raw = proj_cfg.pop("root", None)
    merged = deep_merge(overlay, proj_cfg)
    merged["project"] = selected

    proj_root: str | None = None
    if proj_root_raw is not None and str(proj_root_raw).strip() not in ("", "."):
        proj_root = str(proj_root_raw)
        merged.setdefault("workspace", {})["root"] = proj_root

    download_dir = merged.get("script_importer", {}).get("download_dir")
    if download_dir:
        merged.setdefault("workspace", {})["download_dir"] = str(download_dir)

    return merged, proj_root


def _extract_registry_overlay(
    registry: dict[str, Any],
    project: str | None,
) -> tuple[dict[str, Any], str | None]:
    """Build a flattened overlay dict and optional root path from a registry mapping."""
    overlay = _extract_global_sections(registry)
    projects = registry.get("projects")
    if not isinstance(projects, dict):
        return overlay, None

    selection = _select_project_entry(registry, projects, project)
    if selection is None:
        return overlay, None

    selected, proj_cfg = selection
    return _apply_project_overlay(overlay, selected, proj_cfg)


def _resolve_registry_data(
    explicit_data: dict[str, Any] | None,
    *,
    root_dir: Path | None,
    project: str | None,
) -> dict[str, Any] | None:
    """Return parsed registry data when applicable, or None for isolated root_dir calls."""
    if explicit_data is not None and isinstance(explicit_data.get("projects"), dict):
        return explicit_data

    # Keep explicit root_dir calls hermetic unless --project or GDT_CONFIG is active.
    if (
        root_dir is not None
        and project is None
        and not os.environ.get(GDT_CONFIG_ENV_VAR, "").strip()
    ):
        local_registry = root_dir.resolve() / GDT_REGISTRY_FILENAME
        return _load_toml_file(local_registry) if local_registry.is_file() else None

    registry_path = find_registry_file(start_dir=root_dir)
    if registry_path is not None:
        return _load_toml_file(registry_path)

    if project is not None:
        raise KeyError(f"Project '{project}' requested, but no registry file was found.")

    return None


def _validate_root_project_conflict(
    resolved_root: Path,
    project: str | None,
    registry_root: str | None,
) -> None:
    """Raise ValueError when explicit --root conflicts with a registered --project root."""
    if project is None or registry_root is None:
        return
    expected_root = resolve_workspace_root(cfg_root=registry_root)
    if resolved_root.resolve() != expected_root.resolve():
        raise ValueError(
            f"Conflicting --root ({resolved_root.resolve()}) and --project '{project}' "
            f"(expected root {expected_root.resolve()})."
        )


def _resolve_target_root(root_dir: Path | None, registry_root: str | None) -> Path:
    """Resolve the active workspace root from explicit root_dir, registry, or markers."""
    if root_dir is not None:
        return root_dir.resolve()
    if registry_root is not None:
        return resolve_workspace_root(cfg_root=registry_root)
    return resolve_workspace_root()


def resolve_project_root(
    root_dir: Path | None = None,
    project: str | None = None,
    config_path: Path | None = None,
) -> Path:
    """Resolve the active workspace root from --root, --project registry, or markers.

    Raises:
        FileNotFoundError: If an explicit config_path or GDT_CONFIG does not exist.
        KeyError: If an explicit project name is not found in the registry.
        ValueError: If both root_dir and project are provided and resolve to different roots.
    """
    if root_dir is not None and project is None:
        return resolve_workspace_root(cfg_root=root_dir)

    explicit_data = _load_explicit_config(config_path)
    registry_data = _resolve_registry_data(explicit_data, root_dir=root_dir, project=project)
    proj_root: str | None = None
    if registry_data is not None:
        _, proj_root = _extract_registry_overlay(registry_data, project)

    if root_dir is not None:
        resolved_root = resolve_workspace_root(cfg_root=root_dir)
        _validate_root_project_conflict(resolved_root, project, proj_root)
        return resolved_root

    if proj_root is not None:
        return resolve_workspace_root(cfg_root=proj_root)

    return resolve_workspace_root()


def load_gdt_config(
    root_dir: Path | None = None,
    config_path: Path | None = None,
    *,
    project: str | None = None,
) -> dict[str, Any]:
    """Load and merge GenDesk Tools configuration across all active layers.

    Precedence (lowest to highest):
        1. DEFAULT_GDT_CONFIG
        2. Target repo pyproject.toml [tool.gen_desk_tools]
        3. Optional target repo root gda_conf.toml
        4. Multi-project registry (gen_desk_tools.toml or GDT_CONFIG)
        5. Explicit CLI --config flat override

    Raises:
        FileNotFoundError: If an explicit config_path or GDT_CONFIG does not exist.
        KeyError: If an explicit project name is not found in the registry.
        ValueError: If both root_dir and project are provided and resolve to different roots.
    """
    explicit_data = _load_explicit_config(config_path)
    registry_data = _resolve_registry_data(explicit_data, root_dir=root_dir, project=project)

    registry_overlay: dict[str, Any] = {}
    registry_root: str | None = None
    if registry_data is not None:
        registry_overlay, registry_root = _extract_registry_overlay(registry_data, project)

    # --- Resolve Target Root & Validate Root/Project Parity ---
    root = _resolve_target_root(root_dir, registry_root)
    if root_dir is not None:
        _validate_root_project_conflict(root, project, registry_root)

    merged: dict[str, Any] = copy.deepcopy(DEFAULT_GDT_CONFIG)

    # --- Layer 1: Target Repo pyproject.toml ([tool.gen_desk_tools]) ---
    pyproject_file = root / "pyproject.toml"
    if pyproject_file.is_file():
        pyproject_data = _load_toml_file(pyproject_file)
        gdt_section = pyproject_data.get("tool", {}).get("gen_desk_tools")
        if isinstance(gdt_section, dict):
            merged = deep_merge(merged, gdt_section)

    # --- Layer 2: Optional Target Repo Root gda_conf.toml ---
    gda_conf_file = root / "gda_conf.toml"
    if gda_conf_file.is_file():
        merged = deep_merge(merged, _load_toml_file(gda_conf_file))

    # --- Layer 3: Multi-Project Registry (Overrides Repo Defaults) ---
    if registry_overlay:
        merged = deep_merge(merged, registry_overlay)

    # --- Layer 4: Explicit CLI --config Flat Override ---
    if explicit_data is not None and not isinstance(explicit_data.get("projects"), dict):
        merged = deep_merge(merged, explicit_data)

    return merged
