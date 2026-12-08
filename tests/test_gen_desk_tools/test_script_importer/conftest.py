"""Path: tests/test_gen_desk_tools/test_script_importer/conftest.py

Shared fixtures for gen_desk_tools.script_importer tests.

Operational Role:
    Provides automatic gsi logger handler teardown (preventing Windows tmp_path
    file locks) and a reusable gen_desk_tools.toml registry writer fixture
    shared across test_intake.py and test_intake_config.py.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

__version__ = "1.0.1+build.1"


@pytest.fixture(autouse=True)
def cleanup_gsi_logger() -> Iterator[None]:
    """Close and remove gsi logger handlers after each test to prevent Windows file locks."""
    yield
    logger = logging.getLogger("gsi")
    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)


@pytest.fixture
def write_registry() -> Callable[..., Path]:
    """Return a helper that writes a test gen_desk_tools.toml registry file."""

    def _writer(
        registry_path: Path,
        *,
        download_dir: Path,
        target_project_name: str,
        target_project_root: Path,
        archive_dir: Path | None = None,
        logs_dir: Path | None = None,
        default_project: str | None = None,
        use_script_importer_section: bool = True,
        protected_domains: list[str] | None = None,
    ) -> Path:
        lines: list[str] = []
        if default_project is not None:
            lines.append(f'default_project = "{default_project}"')
        if use_script_importer_section:
            lines.append("[script_importer]")
            lines.append(f'download_dir = "{download_dir.as_posix()}"')
        else:
            lines.append("[workspace]")
            lines.append(f'download_dir = "{download_dir.as_posix()}"')
        lines.append(f"[projects.{target_project_name}]")
        lines.append(f'root = "{target_project_root.as_posix()}"')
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
        registry_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return registry_path

    return _writer
