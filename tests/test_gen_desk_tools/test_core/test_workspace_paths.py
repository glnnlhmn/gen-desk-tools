"""Path: tests/test_gen_desk_tools/test_core/test_workspace_paths.py

POSIX normalization, containment guards, file discovery, and Hypothesis tests for core.workspace.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from gen_desk_tools.core.workspace import (
    MANDATORY_EXCLUSIONS,
    ensure_within_root,
    iter_workspace_files,
    to_posix_rel,
)

__version__ = "1.1.0+build.1"

_WIN_RESERVED = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
_SAFE_SEGMENT = st.from_regex(r"[a-zA-Z0-9][a-zA-Z0-9_\-]{0,15}", fullmatch=True).filter(
    lambda seg: seg.upper() not in _WIN_RESERVED
)

# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: POSIX path normalization, containment, and property-based invariants.
# ==========================================================================


@pytest.mark.unit
def test_to_posix_rel_relative_path_returns_forward_slash_string(
    gdt_workspace: Path,
) -> None:
    """Verify relative workspace paths normalize to POSIX forward-slash strings."""
    rel = Path("src") / "gen_desk_tools" / "core" / "workspace.py"
    assert to_posix_rel(rel, gdt_workspace) == "src/gen_desk_tools/core/workspace.py"


@pytest.mark.unit
def test_to_posix_rel_absolute_path_returns_forward_slash_string(
    gdt_workspace: Path,
) -> None:
    """Verify absolute paths inside the workspace normalize to POSIX relative strings."""
    target = gdt_workspace / "src" / "gda" / "core.py"
    assert to_posix_rel(target, gdt_workspace) == "src/gda/core.py"


@pytest.mark.unit
def test_ensure_within_root_valid_relative_path_returns_resolved_path(
    gdt_workspace: Path,
) -> None:
    """Verify ensure_within_root resolves relative paths anchored to the workspace root."""
    resolved = ensure_within_root(Path("logs/tool.log"), gdt_workspace)
    assert resolved == (gdt_workspace / "logs" / "tool.log").resolve()


@pytest.mark.unit
@settings(suppress_health_check=[HealthCheck.function_scoped_fixture], max_examples=50)
@given(segments=st.lists(_SAFE_SEGMENT, min_size=1, max_size=5))
def test_to_posix_rel_hypothesis_always_produces_clean_posix_relative_path(
    tmp_path: Path,
    segments: list[str],
) -> None:
    """Verify arbitrary nested workspace paths normalize to clean POSIX relative strings."""
    rel_path = Path(*segments)
    expected = "/".join(segments)

    result_rel = to_posix_rel(rel_path, tmp_path)
    result_abs = to_posix_rel(tmp_path / rel_path, tmp_path)

    assert result_rel == expected
    assert result_abs == expected
    assert "\\" not in result_rel
    assert not result_rel.startswith("/")


# ==========================================================================
# GROUP 3: Edge Cases & Boundary Conditions
# Note: Nonexistent discovery targets and single-file suffix filtering.
# ==========================================================================


@pytest.mark.regression
def test_iter_workspace_files_nonexistent_path_returns_empty_tuple(tmp_path: Path) -> None:
    """Verify iter_workspace_files returns an empty tuple when target does not exist."""
    assert iter_workspace_files(tmp_path / "missing_dir") == ()


# ==========================================================================
# GROUP 4: Error Handling & Validation Failures
# Note: Directory-traversal and out-of-root escape guards.
# ==========================================================================


@pytest.mark.regression
def test_ensure_within_root_parent_traversal_raises_value_error(
    gdt_workspace: Path,
) -> None:
    """Verify relative parent traversal escaping the workspace root raises ValueError."""
    with pytest.raises(ValueError, match="Path escapes workspace root"):
        ensure_within_root(Path("../../outside.txt"), gdt_workspace)


@pytest.mark.regression
def test_to_posix_rel_outside_root_raises_value_error(
    gdt_workspace: Path,
    tmp_path: Path,
) -> None:
    """Verify to_posix_rel rejects absolute paths outside the workspace root."""
    external = tmp_path.parent / "external_file.py"
    with pytest.raises(ValueError, match="Path escapes workspace root"):
        to_posix_rel(external, gdt_workspace)


# ==========================================================================
# GROUP 5: Filesystem, CLI & Integration
# Note: Exclusion-aware recursive and single-file workspace discovery.
# ==========================================================================


@pytest.mark.integration
def test_iter_workspace_files_filters_exclusions_and_suffixes(tmp_path: Path) -> None:
    """Verify iter_workspace_files skips excluded directories and filters by suffix."""
    src_dir = tmp_path / "pkg"
    (src_dir / "__pycache__").mkdir(parents=True)
    (src_dir / ".git").mkdir()
    keep_py = src_dir / "alpha.py"
    skip_txt = src_dir / "notes.txt"
    skip_cache = src_dir / "__pycache__" / "alpha.cpython-313.pyc"
    skip_git = src_dir / ".git" / "config.py"
    for f in (keep_py, skip_txt, skip_cache, skip_git):
        f.write_text("x", encoding="utf-8")

    assert "__pycache__" in MANDATORY_EXCLUSIONS
    assert iter_workspace_files(src_dir, suffixes=(".py",)) == (keep_py,)
    assert iter_workspace_files(src_dir) == (keep_py, skip_txt)


@pytest.mark.integration
def test_iter_workspace_files_single_file_respects_suffix_filter(tmp_path: Path) -> None:
    """Verify iter_workspace_files handles a single file target with and without suffix match."""
    py_file = tmp_path / "module.py"
    py_file.write_text("pass\n", encoding="utf-8")

    assert iter_workspace_files(py_file) == (py_file,)
    assert iter_workspace_files(py_file, suffixes=(".py",)) == (py_file,)
    assert iter_workspace_files(py_file, suffixes=(".md",)) == ()
