"""Path: tests/test_gen_desk_tools/test_core/test_backup_atomic.py

Atomic file write, atomic copy, retry backoff, and temp-file cleanup tests for core.backup.
"""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

import pytest

from gen_desk_tools.core.backup import atomic_copy, atomic_write_text

__version__ = "1.1.0+build.2"

# ==========================================================================
# GROUP 4: Error Handling & Validation Failures
# Note: Missing sources, WinError 32 retry backoff, and orphaned temp-file cleanup.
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

    # Simulate a non-retryable OS failure during atomic swap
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
def test_atomic_write_text_suppresses_temp_unlink_oserror_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify atomic_write_text preserves the original error if temp cleanup hits OSError."""
    target = tmp_path / "locked_cleanup.txt"

    def _fail_replace(src: Path, dst: Path) -> None:
        raise OSError("Primary replace failure")

    def _fail_unlink(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError("[WinError 32] Temp file locked during cleanup")

    monkeypatch.setattr(os, "replace", _fail_replace)
    monkeypatch.setattr(Path, "unlink", _fail_unlink)

    with pytest.raises(OSError, match="Primary replace failure"):
        atomic_write_text(target, "content\n")


@pytest.mark.regression
def test_atomic_write_text_retries_transient_winerror_32_and_succeeds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify atomic_write_text retries transient PermissionError locks with exponential backoff."""
    # Arrange
    target = tmp_path / "synced.txt"
    real_replace = os.replace
    attempts = 0
    delays: list[float] = []

    def _flaky_replace(src: Path, dst: Path) -> None:
        nonlocal attempts
        attempts += 1
        if attempts <= 2:
            raise PermissionError("[WinError 32] The process cannot access the file")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", _flaky_replace)
    monkeypatch.setattr(time, "sleep", delays.append)

    # Act
    atomic_write_text(target, "recovered\n")

    # Assert
    assert attempts == 3
    assert delays == pytest.approx([0.1, 0.2])
    assert target.read_text(encoding="utf-8") == "recovered\n"
    assert list(tmp_path.glob("*.tmp")) == []


@pytest.mark.regression
def test_atomic_write_text_persistent_permission_error_exhausts_retries_and_cleans_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify atomic_write_text cleans up temp files and re-raises after 4 failed attempts."""
    # Arrange
    target = tmp_path / "permanently_locked.txt"
    attempts = 0
    delays: list[float] = []

    def _always_locked(src: Path, dst: Path) -> None:
        nonlocal attempts
        attempts += 1
        raise PermissionError("[WinError 32] Persistent file lock")

    monkeypatch.setattr(os, "replace", _always_locked)
    monkeypatch.setattr(time, "sleep", delays.append)

    # Act & Assert
    with pytest.raises(PermissionError, match="Persistent file lock"):
        atomic_write_text(target, "blocked\n")

    assert attempts == 4
    assert delays == pytest.approx([0.1, 0.2, 0.4])
    assert list(tmp_path.glob("*.tmp")) == []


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


@pytest.mark.regression
def test_atomic_copy_suppresses_temp_unlink_oserror_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify atomic_copy preserves the original error if temp cleanup hits OSError."""
    src = tmp_path / "src.txt"
    src.write_text("hello\n", encoding="utf-8")

    def _fail_copy(src_path: Path, dst_path: Path) -> None:
        raise OSError("Primary copy failure")

    def _fail_unlink(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError("[WinError 32] Temp file locked during cleanup")

    monkeypatch.setattr(shutil, "copy2", _fail_copy)
    monkeypatch.setattr(Path, "unlink", _fail_unlink)

    with pytest.raises(OSError, match="Primary copy failure"):
        atomic_copy(src, tmp_path / "dst.txt")


@pytest.mark.regression
def test_atomic_copy_retries_transient_winerror_32_and_succeeds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify atomic_copy retries transient PermissionError locks with exponential backoff."""
    # Arrange
    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_text("copied\n", encoding="utf-8")
    real_replace = os.replace
    attempts = 0
    delays: list[float] = []

    def _flaky_replace(src_path: Path, dst_path: Path) -> None:
        nonlocal attempts
        attempts += 1
        if attempts <= 2:
            raise PermissionError("[WinError 32] The process cannot access the file")
        real_replace(src_path, dst_path)

    monkeypatch.setattr(os, "replace", _flaky_replace)
    monkeypatch.setattr(time, "sleep", delays.append)

    # Act
    atomic_copy(src, dst)

    # Assert
    assert attempts == 3
    assert delays == pytest.approx([0.1, 0.2])
    assert dst.read_text(encoding="utf-8") == "copied\n"
    assert list(tmp_path.glob("*.tmp")) == []


@pytest.mark.regression
def test_atomic_copy_persistent_permission_error_exhausts_retries_and_cleans_temp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify atomic_copy cleans up temp files and re-raises after 4 failed attempts."""
    # Arrange
    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_text("blocked\n", encoding="utf-8")
    attempts = 0
    delays: list[float] = []

    def _always_locked(src_path: Path, dst_path: Path) -> None:
        nonlocal attempts
        attempts += 1
        raise PermissionError("[WinError 32] Persistent copy lock")

    monkeypatch.setattr(os, "replace", _always_locked)
    monkeypatch.setattr(time, "sleep", delays.append)

    # Act & Assert
    with pytest.raises(PermissionError, match="Persistent copy lock"):
        atomic_copy(src, dst)

    assert attempts == 4
    assert delays == pytest.approx([0.1, 0.2, 0.4])
    assert list(tmp_path.glob("*.tmp")) == []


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
