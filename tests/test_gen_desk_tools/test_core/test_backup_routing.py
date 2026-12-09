"""Path: tests/test_gen_desk_tools/test_core/test_backup_routing.py

Protected-domain checks, longest-prefix routing, and Safe Backup snapshot tests.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest

from gen_desk_tools.core.backup import (
    create_safe_backup,
    is_protected_domain,
    resolve_backup_dir,
)

__version__ = "1.1.0+build.1"

# ==========================================================================
# GROUP 1: Smoke & Primary Entrypoints
# Note: End-to-end Safe Backup creation into mirrored archive directories.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.integration
def test_create_safe_backup_writes_mirrored_timestamped_snapshot(
    gdt_workspace: Path,
    gdt_config: dict[str, Any],
) -> None:
    """Verify create_safe_backup copies an existing file into its mirrored archive bucket."""
    target = gdt_workspace / "src" / "gen_desk_tools" / "sample.py"
    target.write_text("print('v1')\n", encoding="utf-8")
    logger = logging.getLogger("test_backup_smoke")

    backup_path = create_safe_backup(
        target,
        gdt_workspace,
        gdt_config,
        logger=logger,
        timestamp="20261119_120000",
    )

    expected = (
        gdt_workspace
        / "archive"
        / "backups_gen_desk_tools"
        / "src"
        / "gen_desk_tools"
        / "sample.py.20261119_120000.bk"
    )
    assert backup_path == expected
    assert backup_path.is_file()
    assert backup_path.read_text(encoding="utf-8") == "print('v1')\n"


# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: Protected-domain matching and longest-prefix backup routing.
# ==========================================================================


@pytest.mark.unit
def test_is_protected_domain_matches_exact_and_nested_paths(
    gdt_workspace: Path,
    gdt_config: dict[str, Any],
) -> None:
    """Verify exact domain roots and nested files return True."""
    assert is_protected_domain(Path("src"), gdt_workspace, gdt_config) is True
    assert is_protected_domain(Path("src/gda/core.py"), gdt_workspace, gdt_config) is True
    assert is_protected_domain(Path("data/setup/seed.sql"), gdt_workspace, gdt_config) is True


@pytest.mark.unit
def test_resolve_backup_dir_selects_longest_matching_prefix(
    gdt_workspace: Path,
    gdt_config: dict[str, Any],
) -> None:
    """Verify more specific routing prefixes override shorter parent prefixes."""
    cfg = {
        **gdt_config,
        "backup_routing": {
            "src": "backups_generic_src",
            "src/gda": "backups_gda",
            "default": "backups_gen_desk_tools",
        },
    }
    target = gdt_workspace / "src" / "gda" / "model" / "person.py"

    result = resolve_backup_dir(target, gdt_workspace, cfg)
    assert result == (gdt_workspace / "archive" / "backups_gda" / "src" / "gda" / "model").resolve()


# ==========================================================================
# GROUP 3: Edge Cases & Boundary Conditions
# Note: Prefix collisions, default bucket fallbacks, dry-run, and missing targets.
# ==========================================================================


@pytest.mark.regression
def test_is_protected_domain_rejects_unprotected_and_prefix_collision_paths(
    gdt_workspace: Path,
    gdt_config: dict[str, Any],
) -> None:
    """Verify sibling folders sharing a prefix (e.g., src_extra) are not treated as protected."""
    assert is_protected_domain(Path("docs/guide.md"), gdt_workspace, gdt_config) is False
    assert is_protected_domain(Path("src_extra/file.py"), gdt_workspace, gdt_config) is False


@pytest.mark.regression
def test_resolve_backup_dir_falls_back_to_default_bucket(
    gdt_workspace: Path,
    gdt_config: dict[str, Any],
) -> None:
    """Verify unmapped workspace paths route to the configured default backup bucket."""
    target = gdt_workspace / "docs" / "notes.md"
    result = resolve_backup_dir(target, gdt_workspace, gdt_config)
    assert result == (gdt_workspace / "archive" / "backups_gen_desk_tools" / "docs").resolve()


@pytest.mark.regression
def test_create_safe_backup_nonexistent_target_returns_none(
    gdt_workspace: Path,
    gdt_config: dict[str, Any],
) -> None:
    """Verify create_safe_backup returns None when backing up a file that does not exist yet."""
    missing = gdt_workspace / "src" / "gen_desk_tools" / "new_file.py"
    assert create_safe_backup(missing, gdt_workspace, gdt_config) is None


@pytest.mark.regression
def test_create_safe_backup_dry_run_skips_disk_write(
    gdt_workspace: Path,
    gdt_config: dict[str, Any],
) -> None:
    """Verify dry_run returns the planned backup path without creating a file on disk."""
    target = gdt_workspace / "src" / "gen_desk_tools" / "dry.py"
    target.write_text("x = 1\n", encoding="utf-8")
    logger = logging.getLogger("test_backup_dry")

    planned_a = create_safe_backup(
        target, gdt_workspace, gdt_config, dry_run=True, timestamp="20261119_120001"
    )
    planned_b = create_safe_backup(
        target, gdt_workspace, gdt_config, logger=logger, dry_run=True, timestamp="20261119_120001"
    )

    assert planned_a == planned_b
    assert planned_a is not None and not planned_a.exists()


@pytest.mark.regression
def test_create_safe_backup_auto_timestamp_without_logger(
    gdt_workspace: Path,
    gdt_config: dict[str, Any],
) -> None:
    """Verify create_safe_backup generates a UTC timestamp and succeeds when logger is None."""
    target = gdt_workspace / "src" / "gen_desk_tools" / "auto_ts.py"
    target.write_text("y = 2\n", encoding="utf-8")

    backup_path = create_safe_backup(target, gdt_workspace, gdt_config)
    assert backup_path is not None
    assert backup_path.is_file()
    assert backup_path.name.startswith("auto_ts.py.")
    assert backup_path.name.endswith(".bk")
