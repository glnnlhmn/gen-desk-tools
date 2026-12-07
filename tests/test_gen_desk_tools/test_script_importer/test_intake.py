"""Path: tests/test_gen_desk_tools/test_script_importer/test_intake.py

Unit, regression, and integration tests for gen_desk_tools.script_importer.intake.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest

from gen_desk_tools.script_importer import intake as intake_mod
from gen_desk_tools.script_importer.intake import run_intake

__version__ = "1.0.1+build.3"


def _close_gsi_logger() -> None:
    """Close and remove gsi logger handlers to prevent Windows tmp_path file locks."""
    logger = logging.getLogger("gsi")
    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)


def _write_registry(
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
) -> None:
    """Write a test gen_desk_tools.toml registry with shared download_dir and project."""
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


# ==========================================================================
# GROUP 1: Smoke & Primary Entrypoints
# Note: End-to-end intake relocation with copy -> verify -> delete and backup.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.integration
def test_run_intake_copies_verifies_and_deletes_staged_file(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify run_intake copies, verifies checksum/size, backs up protected files, and deletes source."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "projects" / "gen_desk"
    target_project.mkdir(parents=True)
    archive_dir = tmp_path / "out_archive"

    registry = tmp_path / "gen_desk_tools.toml"
    _write_registry(
        registry,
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

    try:
        code = run_intake(project="gen_desk", config_path=registry, verbose=True)
    finally:
        _close_gsi_logger()

    assert code == 0
    assert (
        existing_dest.read_text(encoding="utf-8") == '"""Path: src/gen_desk/new_mod.py"""\nx = 1\n'
    )
    assert not staged.exists()
    assert any(archive_dir.rglob("*.bk"))
    assert "-> src/gen_desk/new_mod.py" in capsys.readouterr().out


# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: TOML default_project selection and shared download directory resolution.
# ==========================================================================


@pytest.mark.unit
def test_run_intake_uses_toml_default_project_when_omitted(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify run_intake resolves default_project from gen_desk_tools.toml when project is None."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    custom_default_root = tmp_path / "projects" / "custom_default"
    custom_default_root.mkdir(parents=True)

    registry = tmp_path / "gen_desk_tools.toml"
    _write_registry(
        registry,
        download_dir=shared_downloads,
        target_project_name="custom_default",
        target_project_root=custom_default_root,
        archive_dir=tmp_path / "out_archive",
        logs_dir=tmp_path / "out_logs",
        default_project="custom_default",
    )

    staged = shared_downloads / "staged.py"
    staged.write_text('"""Path: src/custom_default/staged.py"""\nREADY = True\n', encoding="utf-8")

    try:
        code = run_intake(config_path=registry)
    finally:
        _close_gsi_logger()

    dest = custom_default_root / "src" / "custom_default" / "staged.py"
    assert code == 0
    assert dest.is_file()
    assert not staged.exists()
    assert "-> src/custom_default/staged.py" in capsys.readouterr().out


@pytest.mark.unit
def test_registry_discovery_env_root_and_fallback_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify GDT_CONFIG, root_dir registry, empty default_project, and fallback paths."""
    target_project = tmp_path / "target_proj"
    target_project.mkdir(parents=True)
    shared_downloads = tmp_path / "env_downloads"
    shared_downloads.mkdir(parents=True)
    registry = target_project / "gen_desk_tools.toml"
    _write_registry(
        registry,
        download_dir=shared_downloads,
        target_project_name="target_proj",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
        default_project="",
    )

    monkeypatch.setenv("GDT_CONFIG", str(registry))
    try:
        assert run_intake(root_dir=target_project, project="target_proj") == 0
    finally:
        _close_gsi_logger()

    monkeypatch.delenv("GDT_CONFIG", raising=False)
    monkeypatch.setattr(intake_mod, "find_registry_file", lambda **_kw: None)
    monkeypatch.setattr(intake_mod, "resolve_workspace_root", lambda **_kw: tmp_path)
    (tmp_path / "gen_desk_tools.toml").write_text("", encoding="utf-8")
    (target_project / "download").mkdir(parents=True)
    try:
        assert run_intake(root_dir=target_project) == 0
    finally:
        _close_gsi_logger()


@pytest.mark.unit
def test_shared_download_dir_registry_and_non_dict_branches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify shared download dir resolution across registry sections and fallback branches."""
    target_root = tmp_path / "proj"
    target_root.mkdir(parents=True)
    reg_dl = tmp_path / "reg_dl"
    reg_dl.mkdir(parents=True)

    assert intake_mod._read_toml_data(None) == {}

    cfg_non_dict: dict[str, Any] = {
        "script_importer": "invalid",
        "workspace": {"download_dir": "download"},
    }
    reg_data_si: dict[str, Any] = {"script_importer": {"download_dir": str(reg_dl)}}
    resolved_si = intake_mod._resolve_shared_download_dir(
        target_root, cfg_non_dict, None, reg_data_si
    )
    assert resolved_si == reg_dl.resolve()

    reg_data_ws: dict[str, Any] = {"workspace": {"download_dir": str(reg_dl)}}
    resolved_ws = intake_mod._resolve_shared_download_dir(
        target_root, cfg_non_dict, None, reg_data_ws
    )
    assert resolved_ws == reg_dl.resolve()

    pkg_anchor = tmp_path / "pkg_anchor"
    pkg_anchor.mkdir(parents=True)
    (pkg_anchor / "gen_desk_tools.toml").write_text("", encoding="utf-8")
    (pkg_anchor / "download").mkdir(parents=True)
    monkeypatch.setattr(intake_mod, "resolve_workspace_root", lambda **_kw: pkg_anchor)
    resolved_default = intake_mod._resolve_shared_download_dir(
        target_root,
        {"workspace": {"download_dir": "download"}},
        None,
        {},
    )
    assert resolved_default == (pkg_anchor / "download").resolve()


# ==========================================================================
# GROUP 3: Edge Cases & Boundary Conditions
# Note: Empty downloads, missing download dir, skip/clean/overwrite prompts.
# ==========================================================================


@pytest.mark.unit
def test_intake_remaining_fallback_skip_and_force_overwrite_branches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cover registry fallthrough, workspace download_dir, clean=False skip, and force overwrite."""
    # 1. Line 138: _locate_effective_registry falls through to find_registry_file
    empty_root = tmp_path / "no_local_registry"
    empty_root.mkdir(parents=True)
    monkeypatch.delenv("GDT_CONFIG", raising=False)
    monkeypatch.setattr(intake_mod, "find_registry_file", lambda **_kw: None)
    assert intake_mod._locate_effective_registry(root_dir=empty_root, config_path=None) is None
    assert intake_mod._locate_effective_registry(root_dir=None, config_path=None) is None

    # 2. Branch 207->210, Line 220, Branch 227->230 in _resolve_shared_download_dir
    monkeypatch.setattr(intake_mod, "resolve_workspace_root", lambda **_kw: empty_root)
    custom_ws_dl = tmp_path / "custom_ws_dl"
    custom_ws_dl.mkdir(parents=True)

    # Non-default cfg["workspace"]["download_dir"] (line 220) + no pkg registry (207->210)
    resolved_ws_cfg = intake_mod._resolve_shared_download_dir(
        empty_root,
        {"workspace": {"download_dir": str(custom_ws_dl)}},
        None,
        {},
    )
    assert resolved_ws_cfg == custom_ws_dl.resolve()

    # Non-empty registry_data with neither script_importer nor workspace download_dir (227->230)
    resolved_fallback = intake_mod._resolve_shared_download_dir(
        empty_root,
        {"workspace": {"download_dir": "download"}},
        None,
        {"default_project": "gen_desk"},
    )
    assert resolved_fallback == (empty_root / "download").resolve()

    # 3. Lines 253-255 (clean=False skip) + Branch 280->286 (non-protected force=True overwrite)
    target_project = tmp_path / "force_proj"
    target_project.mkdir(parents=True)
    registry = tmp_path / "gen_desk_tools.toml"
    _write_registry(
        registry,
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

    try:
        code = run_intake(config_path=registry, clean=False, force=True)
    finally:
        _close_gsi_logger()

    assert code == 0
    assert unparseable.is_file()
    assert not staged_doc.exists()
    assert existing_doc.read_text(encoding="utf-8") == "<!-- Path: docs/readme.md -->\nv2\n"


@pytest.mark.regression
def test_run_intake_handles_missing_download_dir_and_empty_downloads(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify run_intake returns 1 when download_dir is missing and 0 when empty."""
    target_project = tmp_path / "target_proj"
    target_project.mkdir(parents=True)
    missing_downloads = tmp_path / "missing_downloads"
    registry = tmp_path / "gen_desk_tools.toml"
    _write_registry(
        registry,
        download_dir=missing_downloads,
        target_project_name="target_proj",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
        default_project="target_proj",
        use_script_importer_section=False,
    )

    try:
        missing_code = run_intake(config_path=registry)
        missing_downloads.mkdir(parents=True)
        empty_code = run_intake(config_path=registry)
    finally:
        _close_gsi_logger()

    out = capsys.readouterr().out
    assert missing_code == 1
    assert empty_code == 0
    assert "No intake candidates found" in out


@pytest.mark.regression
def test_run_intake_skips_or_cleans_unparseable_and_non_protected_overwrite(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify unparseable skip/clean prompts and non-protected overwrite prompts."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "target_proj"
    target_project.mkdir(parents=True)
    registry = tmp_path / "gen_desk_tools.toml"
    _write_registry(
        registry,
        download_dir=shared_downloads,
        target_project_name="target_proj",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
        default_project="target_proj",
    )

    bad_file = shared_downloads / "no_header.py"
    bad_file.write_text("print('missing routing header')\n", encoding="utf-8")

    existing_note = target_project / "docs" / "note.md"
    existing_note.parent.mkdir(parents=True)
    existing_note.write_text("old", encoding="utf-8")

    staged_note = shared_downloads / "note.md"
    staged_note.write_text("<!-- Path: docs/note.md -->\nnew\n", encoding="utf-8")

    try:
        monkeypatch.setattr(intake_mod, "prompt_yes_no", lambda _msg: False)
        assert run_intake(config_path=registry, clean=True, force=False) == 0
        assert staged_note.is_file()
        assert bad_file.is_file()

        monkeypatch.setattr(intake_mod, "prompt_yes_no", lambda _msg: True)
        assert run_intake(config_path=registry, clean=True, force=False) == 0
        assert not bad_file.exists()

        assert run_intake(config_path=registry, clean=False, force=False) == 0
        assert not staged_note.exists()
        assert existing_note.read_text(encoding="utf-8") == "<!-- Path: docs/note.md -->\nnew\n"
    finally:
        _close_gsi_logger()

    assert "Purged: no_header.py" in capsys.readouterr().out


# ==========================================================================
# GROUP 4: Error Handling & Validation Failures
# Note: Conflicting roots, missing config files, checksum mismatch, and I/O errors.
# ==========================================================================


@pytest.mark.regression
def test_run_intake_rejects_conflicting_root_and_project(tmp_path: Path) -> None:
    """Verify run_intake fails cleanly when --root and --project resolve to different roots."""
    root_a = tmp_path / "root_a"
    root_b = tmp_path / "root_b"
    root_a.mkdir()
    root_b.mkdir()
    registry = tmp_path / "gen_desk_tools.toml"
    registry.write_text(
        f'[projects.proj_b]\nroot = "{root_b.as_posix()}"\n',
        encoding="utf-8",
    )

    try:
        code = run_intake(root_dir=root_a, project="proj_b", config_path=registry)
    finally:
        _close_gsi_logger()

    assert code == 1


@pytest.mark.regression
def test_run_intake_rejects_missing_env_or_explicit_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify run_intake returns 1 when GDT_CONFIG or config_path does not exist."""
    monkeypatch.setenv("GDT_CONFIG", str(tmp_path / "missing_env.toml"))
    try:
        assert run_intake(root_dir=tmp_path) == 1
    finally:
        _close_gsi_logger()

    monkeypatch.delenv("GDT_CONFIG", raising=False)
    try:
        assert run_intake(config_path=tmp_path / "missing_explicit.toml") == 1
    finally:
        _close_gsi_logger()


@pytest.mark.regression
def test_run_intake_retains_source_when_verification_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify staged source is NOT deleted and bad dest is cleaned if verification fails."""
    shared_downloads = tmp_path / "shared_downloads"
    shared_downloads.mkdir(parents=True)
    target_project = tmp_path / "target_proj"
    target_project.mkdir(parents=True)
    registry = tmp_path / "gen_desk_tools.toml"
    _write_registry(
        registry,
        download_dir=shared_downloads,
        target_project_name="target_proj",
        target_project_root=target_project,
        logs_dir=tmp_path / "out_logs",
    )

    staged = shared_downloads / "bad_verify.py"
    staged.write_text('"""Path: src/mod.py"""\nVALUE = 10\n', encoding="utf-8")

    hashes = iter(["a" * 64, "b" * 64])
    monkeypatch.setattr(intake_mod, "_sha256_file", lambda _p: next(hashes))

    try:
        code = run_intake(project="target_proj", config_path=registry)
    finally:
        _close_gsi_logger()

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
