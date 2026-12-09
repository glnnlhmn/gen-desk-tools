"""Path: tests/test_gen_desk_tools/conftest.py

Shared hermetic pytest fixtures for the GenDesk Tools test suite.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

__version__ = "1.0.2+build.2"

_TOOL_LOGGER_NAMES: tuple[str, ...] = (
    "gsi",
    "gd-import",
    "gd-menu",
    "gdb",
    "gd-backup",
    "gdradon",
    "gd-radon",
    "gd-struct",
    "gdrm",
    "gd-readme",
    "gd-gaps",
    "gd-metrics",
)


@pytest.fixture(autouse=True)
def close_tool_loggers() -> Iterator[None]:
    """Close and remove GDT tool logger handlers after each test to prevent Windows file locks."""
    yield
    for name in _TOOL_LOGGER_NAMES:
        logger = logging.getLogger(name)
        for handler in list(logger.handlers):
            handler.close()
            logger.removeHandler(handler)


@pytest.fixture
def gdt_workspace(tmp_path: Path) -> Path:
    """Provision an isolated synthetic workspace tree under tmp_path."""
    for rel in (
        "src/gda",
        "src/gen_desk_tools",
        "src/system",
        "tests/test_gen_desk_tools",
        "archive/backups_gen_desk_tools",
        "download",
        "logs",
        "reports",
        "gtemp",
    ):
        (tmp_path / rel).mkdir(parents=True, exist_ok=True)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "synthetic-gda"\n',
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture
def gdt_config() -> dict[str, Any]:
    """Provide a baseline in-memory GDT configuration mapping."""
    return {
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
            "src/system": "backups_system",
            "tests/test_system": "backups_system",
            "default": "backups_gen_desk_tools",
        },
        "retention": {
            "max_versions": 5,
            "max_age_days": 90,
        },
    }


@pytest.fixture
def write_gdt_registry() -> Callable[..., Path]:
    """Return a factory that writes a synthetic gen_desk_tools.toml registry file."""

    def _writer(
        registry_path: Path,
        *,
        target_project_name: str,
        target_project_root: Path | str,
        download_dir: Path | None = None,
        archive_dir: Path | None = None,
        logs_dir: Path | None = None,
        default_project: str | None = None,
        use_script_importer_section: bool = True,
        protected_domains: list[str] | None = None,
        extra_toml: str = "",
    ) -> Path:
        lines: list[str] = []
        if default_project is not None:
            lines.append(f'default_project = "{default_project}"')
        if download_dir is not None:
            section = "[script_importer]" if use_script_importer_section else "[workspace]"
            lines.append(section)
            lines.append(f'download_dir = "{download_dir.as_posix()}"')
        root_str = (
            target_project_root.as_posix()
            if isinstance(target_project_root, Path)
            else str(target_project_root)
        )
        lines.append(f"[projects.{target_project_name}]")
        lines.append(f'root = "{root_str}"')
        if archive_dir is not None or logs_dir is not None:
            lines.append(f"[projects.{target_project_name}.workspace]")
            if archive_dir is not None:
                lines.append(f'archive_dir = "{archive_dir.as_posix()}"')
            if logs_dir is not None:
                lines.append(f'logs_dir = "{logs_dir.as_posix()}"')
        if protected_domains is not None:
            formatted = ", ".join(f'"{item}"' for item in protected_domains)
            lines.append(f"[projects.{target_project_name}.code_domains]")
            lines.append(f"protected_domains = [{formatted}]")
        if extra_toml.strip():
            lines.append(extra_toml.strip())
        registry_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return registry_path

    return _writer
