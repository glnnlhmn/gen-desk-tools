"""Path: tests/test_gen_desk_tools/test_script_importer/test_intake.py

Unit, regression, and integration tests for gen_desk_tools.script_importer.intake relocation.
"""

from __future__ import annotations

import errno
import hashlib
import logging
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from gen_desk_tools.script_importer import intake as intake_mod
from gen_desk_tools.script_importer.intake import run_intake

__version__ = "1.1.0+build.9"


# ==========================================================================
# GROUP 1: Smoke & Primary Entrypoints
# Note: End-to-end intake relocation with copy -> verify -> delete and backup.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.integration
def test_run_intake_copies_verifies_and_deletes_staged_file(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    write_registry: Callable[..., Path],
) -> None:
    """Verify run_intake copies, verifies, backs up protected files, and deletes source."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "projects" / "gen_desk"
    target_project.mkdir(parents=True)
    archive_dir = tmp_path / "out_archive"

    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=shared_downloads,
        target_project_name="gen_desk",
        target_project_root=target_project,
        archive_dir=archive_dir,
        logs_dir=tmp_path / "out_logs",
        default_project="gen_desk",
        protected_domains=["src/"],
    )

    existing_dest = target_project / "src" / "gen_desk" / "new_mod.py"
    existing_dest.parent.mkdir(parents=True)
    existing_dest.write_text('"""Path: src/gen_desk/new_mod.py"""\nx = 0\n', encoding="utf-8")

    staged = shared_downloads / "new_mod.py"
    staged.write_text('"""Path: src/gen_desk/new_mod.py"""\nx = 1\n', encoding="utf-8")
    (shared_downloads / ".DS_Store").write_text("ignore", encoding="utf-8")

    code = run_intake(project="gen_desk", config_path=registry, verbose=True)

    assert code == 0
    assert (
        existing_dest.read_text(encoding="utf-8") == '"""Path: src/gen_desk/new_mod.py"""\nx = 1\n'
    )
    assert not staged.exists()
    assert any(archive_dir.rglob("*.bk"))
    assert "-> src/gen_desk/new_mod.py" in capsys.readouterr().out


# ==========================================================================
# GROUP 3: Edge Cases & Boundary Conditions
# Note: Empty downloads, missing download dir, skip/clean/dry-run/overwrite, collisions, >10 MB hash.
# ==========================================================================


@pytest.mark.regression
def test_run_intake_dry_run_previews_move_overwrite_and_duplicates_without_mutation(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    write_registry: Callable[..., Path],
) -> None:
    """Verify #117: dry_run prints planned move/overwrite and skipped duplicates without writing."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "projects" / "gen_desk"
    target_project.mkdir(parents=True)
    archive_dir = tmp_path / "out_archive"
    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=shared_downloads,
        target_project_name="gen_desk",
        target_project_root=target_project,
        archive_dir=archive_dir,
        logs_dir=tmp_path / "out_logs",
        default_project="gen_desk",
        protected_domains=["src/"],
    )

    existing_dest = target_project / "src" / "existing.py"
    existing_dest.parent.mkdir(parents=True)
    existing_dest.write_text('"""Path: src/existing.py"""\nV = 0\n', encoding="utf-8")

    staged_overwrite = shared_downloads / "existing.py"
    staged_overwrite.write_text('"""Path: src/existing.py"""\nV = 1\n', encoding="utf-8")
    older_dup = shared_downloads / "dup.py"
    older_dup.write_text('"""Path: src/dup.py"""\nVERSION = "old"\n', encoding="utf-8")
    newer_dup = shared_downloads / "dup (1).py"
    newer_dup.write_text('"""Path: src/dup.py"""\nVERSION = "new"\n', encoding="utf-8")
    os.utime(older_dup, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    os.utime(newer_dup, ns=(1_700_000_005_000_000_000, 1_700_000_005_000_000_000))

    code = run_intake(project="gen_desk", config_path=registry, dry_run=True)

    assert code == 0
    assert existing_dest.read_text(encoding="utf-8") == '"""Path: src/existing.py"""\nV = 0\n'
    assert staged_overwrite.is_file()
    assert older_dup.is_file()
    assert newer_dup.is_file()
    assert not (target_project / "src" / "dup.py").exists()
    assert not archive_dir.exists() or not any(archive_dir.rglob("*.bk"))
    out = capsys.readouterr().out
    assert "[DRY RUN] Would overwrite: existing.py -> src/existing.py" in out
    assert "[DRY RUN] Would move: dup (1).py -> src/dup.py" in out
    assert "skipped older (dup.py)" in out
    assert "[DRY RUN] Planned 2 relocation(s). No files were modified." in out


@pytest.mark.regression
def test_run_intake_dry_run_clean_lists_files_without_deleting_or_prompting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    write_registry: Callable[..., Path],
) -> None:
    """Verify #117: -c -n lists files that would be removed without prompting or deleting."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "projects" / "gen_desk"
    target_project.mkdir(parents=True)
    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=shared_downloads,
        target_project_name="gen_desk",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
        default_project="gen_desk",
    )

    staged = shared_downloads / "stale.txt"
    staged.write_text("stale\n", encoding="utf-8")

    def _should_not_prompt(_msg: str) -> bool:
        raise AssertionError("dry_run must not prompt")

    monkeypatch.setattr(intake_mod, "prompt_yes_no", _should_not_prompt)

    code = run_intake(project="gen_desk", config_path=registry, clean=True, dry_run=True)

    assert code == 0
    assert staged.is_file()
    out = capsys.readouterr().out
    assert "[DRY RUN] Would delete 1 file(s)" in out
    assert "  x stale.txt" in out


@pytest.mark.regression
def test_run_intake_dry_run_quiet_and_no_relocations_branch(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    write_registry: Callable[..., Path],
) -> None:
    """Verify quiet=True suppresses dry-run stdout and empty plan prints no-relocations notice."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "projects" / "gen_desk"
    target_project.mkdir(parents=True)
    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=shared_downloads,
        target_project_name="gen_desk",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
        default_project="gen_desk",
    )

    stray = shared_downloads / "stray.txt"
    stray.write_text("no header\n", encoding="utf-8")

    assert run_intake(project="gen_desk", config_path=registry, dry_run=True) == 0
    assert "[DRY RUN] No files would be relocated." in capsys.readouterr().out

    assert run_intake(project="gen_desk", config_path=registry, dry_run=True, quiet=True) == 0
    assert capsys.readouterr().out == ""

    assert (
        run_intake(project="gen_desk", config_path=registry, clean=True, dry_run=True, quiet=True)
        == 0
    )
    assert capsys.readouterr().out == ""
    assert stray.is_file()

    # Valid staged file with quiet=True covers the non-printing branch in _preview_relocation
    valid = shared_downloads / "quiet_preview.py"
    valid.write_text('"""Path: src/quiet_preview.py"""\nQ = 1\n', encoding="utf-8")
    assert run_intake(project="gen_desk", config_path=registry, dry_run=True, quiet=True) == 0
    assert capsys.readouterr().out == ""
    assert valid.is_file()
    assert not (target_project / "src" / "quiet_preview.py").exists()


@pytest.mark.regression
def test_run_intake_collision_imports_newest_and_skips_older_duplicate(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    write_registry: Callable[..., Path],
) -> None:
    """Verify newest st_mtime_ns wins when two staged files share a destination."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "projects" / "gen_desk"
    target_project.mkdir(parents=True)
    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=shared_downloads,
        target_project_name="gen_desk",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
        default_project="gen_desk",
    )

    older = shared_downloads / "dup.py"
    older.write_text('"""Path: src/dup.py"""\nVERSION = "old"\n', encoding="utf-8")
    newer = shared_downloads / "dup (1).py"
    newer.write_text('"""Path: src/dup.py"""\nVERSION = "new"\n', encoding="utf-8")

    # Ensure deterministic mtime_ns ordering (newer strictly after older)
    os.utime(older, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    os.utime(newer, ns=(1_700_000_005_000_000_000, 1_700_000_005_000_000_000))

    code = run_intake(project="gen_desk", config_path=registry)

    dest = target_project / "src" / "dup.py"
    assert code == 0
    assert dest.read_text(encoding="utf-8") == '"""Path: src/dup.py"""\nVERSION = "new"\n'
    assert not newer.exists()
    assert older.is_file()
    out = capsys.readouterr().out
    assert "importing newest 'dup (1).py'" in out
    assert "gd-import -c" in out


@pytest.mark.regression
def test_run_intake_collision_identical_timestamp_blocks_tied_files_and_returns_1(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    write_registry: Callable[..., Path],
) -> None:
    """Verify exact st_mtime_ns tie blocks tied files, leaves them intact, and returns 1."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "projects" / "gen_desk"
    target_project.mkdir(parents=True)
    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=shared_downloads,
        target_project_name="gen_desk",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
        default_project="gen_desk",
    )

    first = shared_downloads / "tie_a.py"
    first.write_text('"""Path: src/tie.py"""\nID = "a"\n', encoding="utf-8")
    second = shared_downloads / "tie_b.py"
    second.write_text('"""Path: src/tie.py"""\nID = "b"\n', encoding="utf-8")
    non_colliding = shared_downloads / "ok.py"
    non_colliding.write_text('"""Path: src/ok.py"""\nOK = True\n', encoding="utf-8")

    # Force identical st_mtime_ns on the colliding pair
    same_ns = 1_700_000_010_000_000_000
    os.utime(first, ns=(same_ns, same_ns))
    os.utime(second, ns=(same_ns, same_ns))

    code = run_intake(project="gen_desk", config_path=registry)

    assert code == 1
    assert not (target_project / "src" / "tie.py").exists()
    assert first.is_file()
    assert second.is_file()
    assert (target_project / "src" / "ok.py").is_file()
    assert not non_colliding.exists()
    assert "[ERROR] Intra-batch collision for 'tie.py'" in capsys.readouterr().out


@pytest.mark.regression
def test_resolve_batch_collisions_quiet_suppresses_warning_and_error_output(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify quiet=True suppresses stdout for both newest-wins and tied collisions."""
    logger = logging.getLogger("gd-import-test-quiet")
    dest = tmp_path / "src" / "target.py"

    old_f = tmp_path / "old.py"
    new_f = tmp_path / "new.py"
    old_f.write_text("old", encoding="utf-8")
    new_f.write_text("new", encoding="utf-8")
    os.utime(old_f, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    os.utime(new_f, ns=(1_700_000_002_000_000_000, 1_700_000_002_000_000_000))

    selected, collided = intake_mod._resolve_batch_collisions(
        [(old_f, dest, False), (new_f, dest, False)],
        quiet=True,
        logger=logger,
    )
    assert collided is False
    assert [e[0] for e in selected] == [new_f]
    assert capsys.readouterr().out == ""

    os.utime(new_f, ns=(1_700_000_000_000_000_000, 1_700_000_000_000_000_000))
    selected_tie, collided_tie = intake_mod._resolve_batch_collisions(
        [(old_f, dest, False), (new_f, dest, False)],
        quiet=True,
        logger=logger,
    )
    assert collided_tie is True
    assert selected_tie == []
    assert capsys.readouterr().out == ""


@pytest.mark.regression
def test_run_intake_skips_unparseable_and_force_overwrites_non_protected(
    tmp_path: Path,
    write_registry: Callable[..., Path],
) -> None:
    """Verify clean=False skips unparseable files and force=True overwrites non-protected files."""
    custom_ws_dl = tmp_path / "custom_ws_dl"
    custom_ws_dl.mkdir(parents=True)
    target_project = tmp_path / "force_proj"
    target_project.mkdir(parents=True)
    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=custom_ws_dl,
        target_project_name="force_proj",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
        default_project="force_proj",
    )

    unparseable = custom_ws_dl / "no_header.txt"
    unparseable.write_text("plain text without path header\n", encoding="utf-8")

    existing_doc = target_project / "docs" / "readme.md"
    existing_doc.parent.mkdir(parents=True)
    existing_doc.write_text("v1\n", encoding="utf-8")

    staged_doc = custom_ws_dl / "readme.md"
    staged_doc.write_text("<!-- Path: docs/readme.md -->\nv2\n", encoding="utf-8")

    code = run_intake(config_path=registry, clean=False, force=True)

    assert code == 0
    assert unparseable.is_file()
    assert not staged_doc.exists()
    assert existing_doc.read_text(encoding="utf-8") == "<!-- Path: docs/readme.md -->\nv2\n"


@pytest.mark.regression
def test_run_intake_handles_missing_download_dir_and_empty_downloads(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    write_registry: Callable[..., Path],
) -> None:
    """Verify run_intake returns 1 when download_dir is missing and 0 when empty."""
    target_project = tmp_path / "target_proj"
    target_project.mkdir(parents=True)
    missing_downloads = tmp_path / "missing_downloads"
    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=missing_downloads,
        target_project_name="target_proj",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
        default_project="target_proj",
        use_script_importer_section=False,
    )

    missing_code = run_intake(config_path=registry)
    missing_downloads.mkdir(parents=True)
    empty_code = run_intake(config_path=registry)

    out = capsys.readouterr().out
    assert missing_code == 1
    assert empty_code == 0
    assert "No intake candidates found" in out


@pytest.mark.regression
def test_run_intake_clean_prompts_once_and_skips_import(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    write_registry: Callable[..., Path],
) -> None:
    """Verify #116: standalone -c prompts once, shuts down importing, and lists files only with -v."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "target_proj"
    target_project.mkdir(parents=True)
    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=shared_downloads,
        target_project_name="target_proj",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
        default_project="target_proj",
    )

    bad_file = shared_downloads / "no_header.py"
    bad_file.write_text("print('missing routing header')\n", encoding="utf-8")
    valid_file = shared_downloads / "note.md"
    valid_file.write_text("<!-- Path: docs/note.md -->\nnew\n", encoding="utf-8")

    # Declining single prompt leaves all files untouched and prints cancel notice
    monkeypatch.setattr(intake_mod, "prompt_yes_no", lambda _msg: False)
    assert run_intake(config_path=registry, clean=True, force=False) == 0
    assert bad_file.is_file()
    assert valid_file.is_file()
    assert not (target_project / "docs" / "note.md").exists()
    assert "Clean cancelled." in capsys.readouterr().out

    # Accepting single prompt deletes all files without importing valid_file
    monkeypatch.setattr(intake_mod, "prompt_yes_no", lambda _msg: True)
    assert run_intake(config_path=registry, clean=True, force=False, verbose=False) == 0
    assert not bad_file.exists()
    assert not valid_file.exists()
    assert not (target_project / "docs" / "note.md").exists()
    out = capsys.readouterr().out
    assert "Cleaned 2 file(s)" in out
    assert " x " not in out


@pytest.mark.regression
def test_run_intake_clean_force_verbose_lists_deleted_files(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    write_registry: Callable[..., Path],
) -> None:
    """Verify #116: -c -f -v deletes all visible files without prompting and prints x lines."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "target_proj"
    target_project.mkdir(parents=True)
    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=shared_downloads,
        target_project_name="target_proj",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
        default_project="target_proj",
    )

    junk = shared_downloads / "junk.txt"
    junk.write_text("no header here\n", encoding="utf-8")

    assert run_intake(config_path=registry, clean=True, force=True, verbose=True) == 0
    assert not junk.exists()
    out = capsys.readouterr().out
    assert "Cleaned 1 file(s)" in out
    assert " x junk.txt" in out


@pytest.mark.regression
def test_run_intake_non_protected_overwrite_prompt_declined_and_accepted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    write_registry: Callable[..., Path],
) -> None:
    """Verify non-protected overwrite prompt skips on No and overwrites on Yes."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "target_proj"
    target_project.mkdir(parents=True)
    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=shared_downloads,
        target_project_name="target_proj",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
        default_project="target_proj",
    )

    existing_note = target_project / "docs" / "note.md"
    existing_note.parent.mkdir(parents=True)
    existing_note.write_text("old", encoding="utf-8")
    staged_note = shared_downloads / "note.md"
    staged_note.write_text("<!-- Path: docs/note.md -->\nnew\n", encoding="utf-8")

    # Non-interactive quiet skip covers the quiet=True branch in _relocate_candidate
    assert run_intake(config_path=registry, force=False, no_prompts=True, quiet=True) == 0
    assert staged_note.is_file()
    assert capsys.readouterr().out == ""

    monkeypatch.setattr(intake_mod, "prompt_yes_no", lambda _msg: False)
    assert run_intake(config_path=registry, force=False) == 0
    assert staged_note.is_file()
    assert "No files were relocated." in capsys.readouterr().out

    monkeypatch.setattr(intake_mod, "prompt_yes_no", lambda _msg: True)
    assert run_intake(config_path=registry, force=False) == 0
    assert not staged_note.exists()
    assert existing_note.read_text(encoding="utf-8") == "<!-- Path: docs/note.md -->\nnew\n"


@pytest.mark.regression
def test_sha256_file_matches_full_digest_above_ten_megabytes(tmp_path: Path) -> None:
    """Verify multi-chunk _sha256_file matches full-file SHA-256 for files above 10 MB."""
    # Rare test (RARE-06): >10 MiB spans 160+ reads of the 65,536-byte buffer.
    payload = (b"0123456789abcdef" * 64) * 10240 + b"tail-marker"
    assert len(payload) > 10 * 1024 * 1024

    large_file = tmp_path / "large.bin"
    large_file.write_bytes(payload)

    assert intake_mod._sha256_file(large_file) == hashlib.sha256(payload).hexdigest()


@pytest.mark.regression
def test_list_intake_candidates_ignores_partial_downloads_case_insensitive(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify #119: .crdownload, .part, and .tmp files are ignored case-insensitively."""
    dl_dir = tmp_path / "downloads"
    dl_dir.mkdir()
    keep = dl_dir / "ready.py"
    keep.write_text('"""Path: src/ready.py"""\n', encoding="utf-8")
    (dl_dir / ".hidden.py").write_text("hidden", encoding="utf-8")
    (dl_dir / "active.CRDOWNLOAD").write_text("partial", encoding="utf-8")
    (dl_dir / "archive.part").write_text("partial", encoding="utf-8")
    (dl_dir / "download.Tmp").write_text("partial", encoding="utf-8")

    logger = logging.getLogger("gd-import-test-partial")
    with caplog.at_level(logging.INFO, logger="gd-import-test-partial"):
        found = intake_mod._list_intake_candidates(dl_dir, logger=logger)

    assert found == [keep]
    assert "Ignoring active partial download: active.CRDOWNLOAD" in caplog.text
    assert "Ignoring active partial download: archive.part" in caplog.text
    assert "Ignoring active partial download: download.Tmp" in caplog.text
    # Calling without logger also ignores partial downloads cleanly
    assert intake_mod._list_intake_candidates(dl_dir) == [keep]


@pytest.mark.regression
def test_run_intake_clean_force_preserves_partial_downloads(
    tmp_path: Path,
    write_registry: Callable[..., Path],
) -> None:
    """Verify #119: standalone -c -f never deletes active browser partial-download files."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "target_proj"
    target_project.mkdir(parents=True)
    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=shared_downloads,
        target_project_name="target_proj",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
        default_project="target_proj",
    )

    partial = shared_downloads / "report.crdownload"
    partial.write_text("in progress", encoding="utf-8")
    finished = shared_downloads / "stale.txt"
    finished.write_text("stale", encoding="utf-8")

    assert run_intake(config_path=registry, clean=True, force=True) == 0
    assert partial.is_file()
    assert not finished.exists()


@pytest.mark.regression
def test_list_intake_candidates_logs_notice_for_subdirectories(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify #118: visible subdirectories are ignored and logged at INFO level."""
    dl_dir = tmp_path / "downloads"
    dl_dir.mkdir()
    keep = dl_dir / "ready.py"
    keep.write_text('"""Path: src/ready.py"""\n', encoding="utf-8")
    (dl_dir / "nested_folder").mkdir()
    (dl_dir / ".hidden_dir").mkdir()

    logger = logging.getLogger("gd-import-test-subdir")
    with caplog.at_level(logging.INFO, logger="gd-import-test-subdir"):
        found = intake_mod._list_intake_candidates(dl_dir, logger=logger)

    assert found == [keep]
    assert "Ignoring subdirectory (not traversed): nested_folder/" in caplog.text
    assert ".hidden_dir" not in caplog.text
    # Calling without logger also ignores subdirectories cleanly
    assert intake_mod._list_intake_candidates(dl_dir) == [keep]


# ==========================================================================
# GROUP 4: Error Handling & Validation Failures
# Note: Checksum mismatch, copy/lock errors, EXDEV relocation, unlink failure.
# ==========================================================================


@pytest.mark.regression
def test_run_intake_retains_source_when_verification_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    write_registry: Callable[..., Path],
) -> None:
    """Verify staged source is NOT deleted and bad dest is cleaned if verification fails."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "target_proj"
    target_project.mkdir(parents=True)
    registry = write_registry(
        tmp_path / "gen_desk_tools.toml",
        download_dir=shared_downloads,
        target_project_name="target_proj",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
    )

    staged = shared_downloads / "bad_verify.py"
    staged.write_text('"""Path: src/mod.py"""\nVALUE = 10\n', encoding="utf-8")

    hashes = iter(["a" * 64, "b" * 64])
    monkeypatch.setattr(intake_mod, "_sha256_file", lambda _p: next(hashes))

    code = run_intake(project="target_proj", config_path=registry)

    assert code == 0
    assert staged.is_file()
    assert not (target_project / "src" / "mod.py").exists()


@pytest.mark.regression
def test_copy_verify_and_delete_edge_cases(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify copy error, missing destination, and source unlink failure handling."""
    logger = logging.getLogger("gsi")
    src = tmp_path / "src.txt"
    dst = tmp_path / "dst.txt"
    src.write_text("payload", encoding="utf-8")

    def _raise_copy_error(*_a: Any, **_kw: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(intake_mod, "atomic_copy", _raise_copy_error)
    assert intake_mod._copy_verify_and_delete(src, dst, logger) is False

    monkeypatch.setattr(intake_mod, "atomic_copy", lambda *_a, **_kw: None)
    assert intake_mod._copy_verify_and_delete(src, dst, logger) is False

    def _real_copy(s: Path, d: Path) -> None:
        d.write_text(s.read_text(encoding="utf-8"), encoding="utf-8")

    def _fail_unlink(self: Path, *_a: Any, **_kw: Any) -> None:
        raise OSError("file locked")

    monkeypatch.setattr(intake_mod, "atomic_copy", _real_copy)
    monkeypatch.setattr(Path, "unlink", _fail_unlink)
    assert intake_mod._copy_verify_and_delete(src, dst, logger) is True
    assert "[WARN] Relocated" in capsys.readouterr().out


@pytest.mark.regression
def test_copy_verify_and_delete_handles_windows_permission_error_on_copy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify PermissionError during copy fails cleanly and retains staged source."""
    # Rare test (RARE-01): Windows file-lock contention during copy.
    logger = logging.getLogger("gsi")
    src = tmp_path / "locked_src.py"
    dst = tmp_path / "locked_dst.py"
    src.write_text("VALUE = 1\n", encoding="utf-8")

    def _raise_permission_error(*_a: Any, **_kw: Any) -> None:
        raise PermissionError(errno.EACCES, "sharing violation")

    monkeypatch.setattr(intake_mod, "atomic_copy", _raise_permission_error)

    assert intake_mod._copy_verify_and_delete(src, dst, logger) is False
    assert src.is_file()
    assert not dst.exists()
    assert "[ERROR] Failed to copy" in capsys.readouterr().out


@pytest.mark.regression
def test_copy_verify_and_delete_handles_windows_permission_error_on_unlink(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify PermissionError during source cleanup warns after verified copy."""
    # Rare test (RARE-01): Windows handle lingering on staged file after copy.
    logger = logging.getLogger("gsi")
    src = tmp_path / "staged.py"
    dst = tmp_path / "dest.py"
    src.write_text("VALUE = 2\n", encoding="utf-8")

    def _fail_permission_unlink(self: Path, *_a: Any, **_kw: Any) -> None:
        raise PermissionError(errno.EACCES, "locked by sync client")

    monkeypatch.setattr(Path, "unlink", _fail_permission_unlink)

    assert intake_mod._copy_verify_and_delete(src, dst, logger) is True
    assert dst.read_text(encoding="utf-8") == "VALUE = 2\n"
    assert src.is_file()
    assert "[WARN] Relocated" in capsys.readouterr().out


@pytest.mark.regression
def test_copy_verify_and_delete_succeeds_when_cross_drive_replace_raises_exdev(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify cross-drive EXDEV does not block copy-verify-delete relocation."""
    # Rare test (RARE-02): Cross-device rename raises EXDEV; same-dir atomic replace succeeds.
    logger = logging.getLogger("gsi")
    src = tmp_path / "download" / "cross_drive.py"
    dst = tmp_path / "repo" / "src" / "cross_drive.py"
    src.parent.mkdir(parents=True)
    dst.parent.mkdir(parents=True)
    src.write_text("CROSS_DRIVE = True\n", encoding="utf-8")

    real_replace = os.replace

    def _cross_drive_replace(src_arg: Any, dst_arg: Any) -> None:
        if Path(src_arg).parent != Path(dst_arg).parent:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        real_replace(src_arg, dst_arg)

    monkeypatch.setattr(os, "replace", _cross_drive_replace)

    assert intake_mod._copy_verify_and_delete(src, dst, logger) is True
    assert dst.read_text(encoding="utf-8") == "CROSS_DRIVE = True\n"
    assert not src.exists()
