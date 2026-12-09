"""Path: src/gen_desk_tools/metrics/config.py

Layered configuration loader for gd_metrics with 4-tier diagnostic logging.

Operational Role:
    Resolves runtime telemetry settings across layered TOML sources
    (pyproject.toml -> gen_desk_tools.toml registry -> project config/metrics.toml
    -> optional GDA_METRICS_CONFIG override), GDA_METRICS_* environment variables,
    and explicit CLI overrides—producing immutable MetricsConfig and BatchDefinition
    records for downstream collectors and exporters.

Classes:
    BatchDefinition: Declarative batch grouping mapping source and test paths.
    MetricsConfig: Immutable runtime configuration for a gd_metrics execution.

Functions:
    load_config: Load and merge gd_metrics configuration across all layers.
    resolve_batches: Filter configured batches by active scopes or explicit IDs.
"""

from __future__ import annotations

import logging
import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gen_desk_tools.core.config import deep_merge, load_gdt_config, resolve_project_root
from gen_desk_tools.core.logging import VERBOSE

__version__ = "1.0.2+build.5"

__all__ = [
    "BatchDefinition",
    "DEFAULT_CONFIG_REL_PATH",
    "DEFAULT_COVERAGE_GATES",
    "DEFAULT_PACKAGE_CONFIG_REL_PATH",
    "MetricsConfig",
    "VALID_SCOPES",
    "load_config",
    "resolve_batches",
]

logger = logging.getLogger(__name__)

DEFAULT_PACKAGE_CONFIG_REL_PATH = Path("src/gen_desk_tools/gen_desk_tools.toml")
DEFAULT_CONFIG_REL_PATH = Path("config/metrics.toml")
VALID_SCOPES = frozenset({"gda", "system", "cli", "gen_desk", "gd_tools", "all"})
DEFAULT_COVERAGE_GATES: dict[str, float] = {
    "gda": 95.0,
    "cli": 95.0,
    "system": 100.0,
    "gen_desk": 85.0,
    "gd_tools": 100.0,
}

_VALID_TELEMETRY_KEYS = frozenset(
    {
        "default_scopes",
        "sync_sheets_by_default",
        "sheet_id",
        "sheet_url",
        "write_local_report",
        "local_report_dir",
        "pytest_basetemp",
    }
)
_VALID_ENV_KEYS = frozenset(
    {
        "GDA_METRICS_CONFIG",
        "GDA_METRICS_SCOPE",
        "GDA_METRICS_SYNC_SHEETS",
        "GDA_METRICS_SHEET_ID",
        "GDA_METRICS_SHEET_URL",
        "GDA_METRICS_GOOGLE_CREDS",
    }
)
_GDT_REGISTRY_SECTIONS = frozenset(
    {
        "projects",
        "default_project",
        "workspace",
        "logging",
        "code_domains",
        "backup_routing",
        "retention",
        "script_importer",
        "metrics",
        "readme_gen",
    }
)


@dataclass(frozen=True)
class BatchDefinition:
    """Declarative batch grouping mapping source and test directories."""

    id: str
    scope: str
    tier: str
    paths: tuple[str, ...]
    test_paths: tuple[str, ...]


@dataclass(frozen=True)
class MetricsConfig:
    """Immutable runtime configuration for a gd_metrics execution."""

    workspace_root: Path
    config_path: Path
    scopes: tuple[str, ...]
    batch_filter: tuple[str, ...]
    sync_sheets: bool
    sheet_id: str
    sheet_url: str
    google_creds_path: str
    write_local_report: bool
    local_report_dir: Path
    pytest_basetemp: Path
    ruff_line_length: int
    registered_markers: tuple[str, ...]
    coverage_gates: Mapping[str, float]
    batches: tuple[BatchDefinition, ...]


def _read_toml_file(path: Path) -> dict[str, Any]:
    """Load a UTF-8 TOML file into a dictionary, returning empty if missing."""
    if not path.exists():
        logger.debug("Optional TOML file not found (skipping): %s", path)
        return {}
    logger.log(VERBOSE, "Reading TOML configuration file: %s", path)
    try:
        raw_text = path.read_text(encoding="utf-8")
        return tomllib.loads(raw_text)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        logger.error("Failed to load TOML file %s: %s", path, exc)
        raise


def _validate_env_keys(environ: Mapping[str, str]) -> None:
    """Reject unrecognized GDA_METRICS_* environment variable names."""
    unknown = sorted(
        key for key in environ if key.startswith("GDA_METRICS_") and key not in _VALID_ENV_KEYS
    )
    if unknown:
        msg = f"Unknown environment variable(s): {', '.join(unknown)}"
        logger.error(msg)
        raise KeyError(msg)


def _validate_telemetry_keys(telemetry: Mapping[str, Any]) -> None:
    """Reject unrecognized setting names under [telemetry]."""
    unknown = sorted(key for key in telemetry if key not in _VALID_TELEMETRY_KEYS)
    if unknown:
        msg = f"Unknown telemetry setting(s): {', '.join(unknown)}"
        logger.error(msg)
        raise KeyError(msg)


def _parse_bool_env(value: str) -> bool:
    """Parse a boolean environment variable string into a strict bool."""
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    msg = f"Invalid boolean value for environment variable: {value!r}"
    logger.error(msg)
    raise ValueError(msg)


def _parse_markers(pyproject_data: Mapping[str, Any]) -> tuple[str, ...]:
    """Extract registered pytest marker names from pyproject.toml."""
    tool = pyproject_data.get("tool", {})
    pytest_opts = tool.get("pytest", {}).get("ini_options", {})
    raw_markers = pytest_opts.get("markers", [])
    markers: list[str] = []
    for entry in raw_markers:
        # Pytest marker declarations use "name: description"; keep only the name.
        name = str(entry).split(":", maxsplit=1)[0].strip()
        if name:
            markers.append(name)
    return tuple(markers)


def _parse_batches(config_data: Mapping[str, Any]) -> tuple[BatchDefinition, ...]:
    """Build immutable BatchDefinition tuples from merged metrics config."""
    parsed: list[BatchDefinition] = []
    for item in config_data.get("batches", []):
        try:
            batch_id = str(item["id"])
            scope = str(item["scope"])
        except KeyError as exc:
            logger.error("Batch definition missing required key: %s", exc)
            raise
        parsed.append(
            BatchDefinition(
                id=batch_id,
                scope=scope,
                tier=str(item.get("tier", "")),
                paths=tuple(str(p) for p in item.get("paths", [])),
                test_paths=tuple(str(p) for p in item.get("test_paths", [])),
            )
        )
    return tuple(parsed)


def _validate_scopes(
    scopes: tuple[str, ...],
    *,
    allowed_scopes: frozenset[str] = VALID_SCOPES,
) -> tuple[str, ...]:
    """Validate requested subsystem scopes against built-in and project-defined scopes."""
    invalid = [s for s in scopes if s not in allowed_scopes]
    if invalid:
        msg = f"Unsupported scope(s): {', '.join(invalid)}"
        logger.error(msg)
        raise ValueError(msg)
    return scopes


def _resolve_scopes(
    telemetry: Mapping[str, Any],
    environ: Mapping[str, str],
    cli_scopes: tuple[str, ...] | None,
    *,
    project_scopes: frozenset[str] = frozenset(),
) -> tuple[str, ...]:
    """Resolve and validate effective scopes across config, env, and CLI layers."""
    default_scopes = tuple(str(s) for s in telemetry.get("default_scopes", ["all"]))
    env_scope = environ.get("GDA_METRICS_SCOPE", "").strip()
    if env_scope:
        effective = tuple(s.strip() for s in env_scope.split(",") if s.strip())
    else:
        effective = default_scopes
    if cli_scopes:
        effective = cli_scopes
    return _validate_scopes(effective, allowed_scopes=VALID_SCOPES | project_scopes)


def _resolve_sync_sheets(
    telemetry: Mapping[str, Any],
    environ: Mapping[str, str],
    cli_no_sheets: bool,
    cli_batches: tuple[str, ...] | None = None,
) -> bool:
    """Resolve whether Google Sheets sync is enabled across config, env, and CLI."""
    if cli_batches:
        logger.info(
            "Partial batch run requested (--batch); skipping Google Sheets sync (JSON only)."
        )
        return False
    sync_sheets = bool(telemetry.get("sync_sheets_by_default", True))
    env_sync = environ.get("GDA_METRICS_SYNC_SHEETS", "").strip()
    if env_sync:
        sync_sheets = _parse_bool_env(env_sync)
    if cli_no_sheets:
        sync_sheets = False
    return sync_sheets


def _resolve_path_setting(root: Path, raw_value: str) -> Path:
    """Resolve an absolute path directly or anchor a relative path to root."""
    candidate = Path(raw_value)
    return candidate.resolve() if candidate.is_absolute() else (root / candidate)


def _apply_registry_metrics_overlay(
    merged_metrics: dict[str, Any],
    gdt_metrics: Mapping[str, Any],
) -> dict[str, Any]:
    """Overlay project-level [projects.<name>.metrics] registry fields into telemetry."""
    telemetry_overlay: dict[str, Any] = {}
    for key in ("sheet_id", "sheet_url", "default_scopes", "pytest_basetemp"):
        val = gdt_metrics.get(key)
        if val is not None and val != "":
            telemetry_overlay[key] = val
    if telemetry_overlay:
        return deep_merge(merged_metrics, {"telemetry": telemetry_overlay})
    return merged_metrics


def _resolve_workspace_root_arg(
    workspace_root: Path | None,
    project: str | None,
    config_path: Path | None = None,
) -> Path:
    """Resolve the active workspace root from explicit root, --project/--config, or cwd."""
    if workspace_root is not None:
        return workspace_root.resolve()
    if project is not None or config_path is not None:
        return resolve_project_root(project=project, config_path=config_path)
    return Path.cwd().resolve()


def _resolve_tool_config_path(root: Path, gdt_metrics_cfg: Any) -> Path:
    """Resolve the project metrics.toml path, defaulting to config/metrics.toml."""
    configured_rel = (
        str(gdt_metrics_cfg.get("config", "")).strip() if isinstance(gdt_metrics_cfg, dict) else ""
    )
    return (
        _resolve_path_setting(root, configured_rel)
        if configured_rel
        else (root / DEFAULT_CONFIG_REL_PATH)
    )


def _merge_base_toml_layers(
    root: Path,
    gdt_cfg: Mapping[str, Any],
    pyproject_data: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], Path]:
    """Merge pyproject, package TOML, tool metrics.toml, and registry metrics overlay."""
    ws_cfg: dict[str, Any] = dict(gdt_cfg.get("workspace", {}))
    merged_metrics: dict[str, Any] = {}

    pyproject_metrics = pyproject_data.get("tool", {}).get("gen_desk_tools", {}).get("metrics")
    if isinstance(pyproject_metrics, dict):
        merged_metrics = deep_merge(merged_metrics, pyproject_metrics)

    pkg_data = _read_toml_file(root / DEFAULT_PACKAGE_CONFIG_REL_PATH)
    if isinstance(pkg_data.get("workspace"), dict):
        ws_cfg = deep_merge(ws_cfg, pkg_data["workspace"])
    if isinstance(pkg_data.get("metrics"), dict):
        merged_metrics = deep_merge(merged_metrics, pkg_data["metrics"])

    gdt_metrics_cfg = gdt_cfg.get("metrics")
    tool_config_path = _resolve_tool_config_path(root, gdt_metrics_cfg)
    tool_data = _read_toml_file(tool_config_path)
    if tool_data:
        merged_metrics = deep_merge(merged_metrics, tool_data)

    if isinstance(gdt_metrics_cfg, dict):
        merged_metrics = _apply_registry_metrics_overlay(merged_metrics, gdt_metrics_cfg)

    return ws_cfg, merged_metrics, tool_config_path


def _is_gdt_registry_toml(data: Mapping[str, Any]) -> bool:
    """Return True when a TOML file uses GDT registry/config top-level sections."""
    return any(section in data for section in _GDT_REGISTRY_SECTIONS)


def _load_cli_override_data(config_path: Path | None) -> dict[str, Any] | None:
    """Validate and parse an explicit --config TOML file before layered merging."""
    if config_path is None:
        return None
    if not config_path.exists():
        msg = f"Explicit config file not found: {config_path}"
        logger.error(msg)
        raise FileNotFoundError(msg)
    return _read_toml_file(config_path)


def _apply_explicit_config_layer(
    merged_metrics: dict[str, Any],
    config_path: Path | None,
    cli_data: dict[str, Any] | None,
    environ: Mapping[str, str],
    default_path: Path,
) -> tuple[dict[str, Any], Path]:
    """Merge direct metrics --config data or an explicit GDA_METRICS_CONFIG file."""
    if config_path is not None and cli_data is not None and not _is_gdt_registry_toml(cli_data):
        return deep_merge(merged_metrics, cli_data), config_path

    env_cfg = environ.get("GDA_METRICS_CONFIG", "").strip()
    if not env_cfg:
        return merged_metrics, default_path

    explicit_path = Path(env_cfg)
    if not explicit_path.exists():
        msg = f"Explicit config file not found: {explicit_path}"
        logger.error(msg)
        raise FileNotFoundError(msg)

    custom_data = _read_toml_file(explicit_path)
    return deep_merge(merged_metrics, custom_data), explicit_path


def _parse_coverage_gates(merged_metrics: Mapping[str, Any]) -> dict[str, float]:
    """Build subsystem coverage thresholds from defaults overlaid with TOML gates."""
    gates = dict(DEFAULT_COVERAGE_GATES)
    try:
        gates.update(
            {
                str(k): float(v)
                for k, v in merged_metrics.get("gates", {}).get("coverage", {}).items()
            }
        )
    except (TypeError, ValueError) as exc:
        logger.error("Invalid coverage gate value in configuration: %s", exc)
        raise ValueError(f"Invalid coverage gate value: {exc}") from exc
    return gates


def load_config(
    workspace_root: Path | None = None,
    config_path: Path | None = None,
    env: Mapping[str, str] | None = None,
    *,
    project: str | None = None,
    cli_scopes: tuple[str, ...] | None = None,
    cli_batches: tuple[str, ...] | None = None,
    cli_sheet_url: str | None = None,
    cli_no_sheets: bool = False,
) -> MetricsConfig:
    """Load and merge gd_metrics configuration across all precedence layers.

    Precedence (lowest to highest):
        1. Workspace pyproject.toml & core GDT defaults ([tool.gen_desk_tools])
        2. Package root src/gen_desk_tools/gen_desk_tools.toml
        3. Tool level config/metrics.toml (or [metrics] config path in GDT config)
        4. Multi-project registry [projects.<name>.metrics] & --config GDT overrides
        5. Optional GDA_METRICS_CONFIG override file
        6. GDA_METRICS_* environment variables & explicit CLI override arguments
    """
    # --- Layer 0: Validate Explicit Config Path, Root & Environment Keys ---
    cli_data = _load_cli_override_data(config_path)
    root = _resolve_workspace_root_arg(workspace_root, project, config_path)
    environ = os.environ if env is None else env
    logger.info("Loading gd_metrics configuration for workspace: %s", root)
    _validate_env_keys(environ)

    # --- Layers 1-5: Layered TOML & Explicit Override Resolution ---
    gdt_cfg = load_gdt_config(root_dir=root, config_path=config_path, project=project)
    pyproject_data = _read_toml_file(root / "pyproject.toml")
    ws_cfg, merged_metrics, tool_config_path = _merge_base_toml_layers(
        root, gdt_cfg, pyproject_data
    )
    merged_metrics, resolved_config_path = _apply_explicit_config_layer(
        merged_metrics, config_path, cli_data, environ, tool_config_path
    )
    logger.log(VERBOSE, "Active metrics config path resolved to: %s", resolved_config_path)

    # --- Validate Telemetry, Batches & Tool Baselines ---
    telemetry = merged_metrics.get("telemetry", {})
    _validate_telemetry_keys(telemetry)
    batches = _parse_batches(merged_metrics)
    project_scopes = frozenset(b.scope for b in batches)

    default_reports_dir = str(ws_cfg.get("reports_dir", "reports"))
    default_basetemp = f"{ws_cfg.get('gtemp_dir', 'gtemp')}/pytest_tmp"
    ruff_line_length = int(pyproject_data.get("tool", {}).get("ruff", {}).get("line-length", 100))
    registered_markers = _parse_markers(pyproject_data)
    gates = _parse_coverage_gates(merged_metrics)

    # --- Layer 6: Resolve Scopes, Sync & Sheet Targets ---
    effective_scopes = _resolve_scopes(
        telemetry, environ, cli_scopes, project_scopes=project_scopes
    )
    sync_sheets = _resolve_sync_sheets(telemetry, environ, cli_no_sheets, cli_batches=cli_batches)

    sheet_id = environ.get("GDA_METRICS_SHEET_ID", str(telemetry.get("sheet_id", ""))).strip()
    sheet_url = environ.get("GDA_METRICS_SHEET_URL", str(telemetry.get("sheet_url", ""))).strip()
    if cli_sheet_url:
        sheet_url = cli_sheet_url.strip()

    logger.debug(
        "Resolved MetricsConfig: scopes=%s, sync_sheets=%s, batches=%d",
        effective_scopes,
        sync_sheets,
        len(batches),
    )

    return MetricsConfig(
        workspace_root=root,
        config_path=resolved_config_path,
        scopes=effective_scopes,
        batch_filter=cli_batches or (),
        sync_sheets=sync_sheets,
        sheet_id=sheet_id,
        sheet_url=sheet_url,
        google_creds_path=environ.get("GDA_METRICS_GOOGLE_CREDS", "").strip(),
        write_local_report=bool(telemetry.get("write_local_report", True)),
        local_report_dir=_resolve_path_setting(
            root, str(telemetry.get("local_report_dir", default_reports_dir))
        ),
        pytest_basetemp=_resolve_path_setting(
            root, str(telemetry.get("pytest_basetemp", default_basetemp))
        ),
        ruff_line_length=ruff_line_length,
        registered_markers=registered_markers,
        coverage_gates=gates,
        batches=batches,
    )


def resolve_batches(config: MetricsConfig) -> tuple[BatchDefinition, ...]:
    """Filter configured batches by active scopes and optional explicit batch IDs."""
    # --- Explicit Batch ID Selection ---
    if config.batch_filter:
        wanted = set(config.batch_filter)
        matched = tuple(b for b in config.batches if b.id in wanted)
        found_ids = {b.id for b in matched}
        missing = sorted(wanted - found_ids)
        if missing:
            msg = f"Unknown batch ID(s): {', '.join(missing)}"
            logger.error(msg)
            raise ValueError(msg)
        return matched

    # --- Scope-Based Selection ---
    if "all" in config.scopes:
        return config.batches

    active_scopes = set(config.scopes)
    return tuple(b for b in config.batches if b.scope in active_scopes)
