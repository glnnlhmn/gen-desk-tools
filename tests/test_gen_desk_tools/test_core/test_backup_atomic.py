"""Path: tests/test_gen_desk_tools/test_core/test_backup_atomic.py

Atomic file write, atomic copy, and temp-file cleanup failure tests for core.backup.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from gen_desk_tools.core.backup import atomic_copy, atomic_write_text

__version__ = "1.0.1+build.1"

# ==========================================================================
# GROUP 4: Error Handling & Validation Failures
# Note: Missing sources and orphaned temp-file cleanup on write/copy failures.
# ==========================================================================


@pytest.mark.regression
def test_atomic_copy_missing_source_raises_file_not_found(tmp_path: Path) -> None:
    """Verify atomic_copy raises FileNotFoundError when the source file does not exist."""
    with pytest.raises(FileNotFoundError, match="Source file does not exist"):
        atomic_copy(tmp_path / "missing.txt", tmp_path / "dest.txt")


@pytest.mark.regression
def test_atomic_write_text_replace_failure_cleans_temp_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify atomic_write_text removes its staging temp file when os.replace fails."""
    target = tmp_path / "locked.txt"

    # Simulate a Windows file-locking collision during atomic swap
    def _fail_replace(src: Path, dst: Path) -> None:
        raise OSError("Simulated lock failure")

    monkeypatch.setattr(os, "replace", _fail_replace)

    with pytest.raises(OSError, match="Simulated lock failure"):
        atomic_write_text(target, "content\n")

    assert list(tmp_path.glob("*.tmp")) == []


@pytest.mark.regression
def test_atomic_write_text_cleanup_skips_already_removed_temp_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify atomic_write_text handles errors cleanly if the temp file was already removed."""
    target = tmp_path / "vanished.txt"

    def _unlink_then_fail(src: Path, dst: Path) -> None:
        Path(src).unlink()
        raise OSError("Simulated post-unlink failure")

    monkeypatch.setattr(os, "replace", _unlink_then_fail)

    with pytest.raises(OSError, match="Simulated post-unlink failure"):
        atomic_write_text(target, "content\n")


@pytest.mark.regression
def test_atomic_copy_failure_cleans_temp_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify atomic_copy removes its staging temp file when shutil.copy2 fails."""
    src = tmp_path / "src.txt"
    src.write_text("hello\n", encoding="utf-8")

    def _fail_copy(src_path: Path, dst_path: Path) -> None:
        raise OSError("Simulated copy failure")

    monkeypatch.setattr(shutil, "copy2", _fail_copy)

    with pytest.raises(OSError, match="Simulated copy failure"):
        atomic_copy(src, tmp_path / "dst.txt")

    assert list(tmp_path.glob("*.tmp")) == []


@pytest.mark.regression
def test_atomic_copy_cleanup_skips_already_removed_temp_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify atomic_copy handles errors cleanly if the temp file was already removed."""
    src = tmp_path / "src.txt"
    src.write_text("hello\n", encoding="utf-8")

    def _unlink_then_fail(src_path: Path, dst_path: Path) -> None:
        Path(dst_path).unlink()
        raise OSError("Simulated copy unlink failure")

    monkeypatch.setattr(shutil, "copy2", _unlink_then_fail)

    with pytest.raises(OSError, match="Simulated copy unlink failure"):
        atomic_copy(src, tmp_path / "dst.txt")


# ==========================================================================
# GROUP 5: Filesystem, CLI & Integration
# Note: Atomic text write creation and overwrite verification on disk.
# ==========================================================================


@pytest.mark.integration
def test_atomic_write_text_creates_parents_and_writes_lf_utf8(tmp_path: Path) -> None:
    """Verify atomic_write_text creates missing parent dirs and writes UTF-8 LF text."""
    target = tmp_path / "nested" / "dir" / "output.txt"
    atomic_write_text(target, "line1\nline2\n")

    assert target.read_bytes() == b"line1\nline2\n"
