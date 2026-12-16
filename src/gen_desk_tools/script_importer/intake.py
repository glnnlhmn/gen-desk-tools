"""Path: src/gen_desk_tools/script_importer/intake.py

Hermetic file intake orchestrator for GenDesk Script Importer (gd-import / gsi).

Operational Role:
    Resolves a single target project root using default_project from
    gen_desk_tools.toml (falling back to DEFAULT_PROJECT_NAME only when omitted),
    locates the single shared downloads directory from gen_desk_tools.toml / GDT
    config, routes gtemp/ headers to the configured gtemp_dir (defaulting to
    C:/gen_desk_local/gtemp unless an explicit --root is provided), enforces
    mandatory Safe Backups on protected domains (skipping backups and overwrite
    prompts for gtemp/ scratch items), supports --no-prompts and -q/--quiet
    execution, and relocates staged files across drives/roots via
    copy -> verify -> delete.

Functions:
    run_intake: Execute the end-to-end shared-download intake and relocation workflow.
"""

from __future__ import annotations

import hashlib
import logging
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

from gen_desk_tools.core.backup import atomic_copy, create_safe_backup, is_protected_domain
from gen_desk_tools.core.cli import prompt_yes_no
from gen_desk_tools.core.config import (
    DEFAULT_GDT_CONFIG,
    DEFAULT_PROJECT_NAME,
    GDT_REGISTRY_FILENAME,
    load_gdt_config,
    resolve_default_project,
    resolve_project_root,
    resolve_registry_path,
)
from gen_desk_tools.core.logging import setup_tool_logger
from gen_desk_tools.core.workspace import (
    ensure_within_root,
    resolve_operational_dir,
    resolve_workspace_root,
    to_posix_rel,
)
from gen_desk_tools.script_importer.headers import parse_metadata_header

__version__ = "1.1.0+build.4"

__all__ = [
    "run_intake",
]

DEFAULT_GTEMP_DIR = Path("C:/gen_desk_local/gtemp")


def _sha256_file(path: Path) -> str:
    """Compute hex SHA-256 digest of a file in streaming chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_verify_and_delete(
    candidate: Path,
    dest_path: Path,
    logger: logging.Logger,
) -> bool:
    """Copy candidate to dest_path atomically, verify integrity, and remove candidate."""
    src_size = candidate.stat().st_size
    src_hash = _sha256_file(candidate)

    try:
        atomic_copy(candidate, dest_path)
    except Exception as exc:
        logger.error("Failed to copy %s -> %s: %s", candidate, dest_path, exc)
        print(f"[ERROR] Failed to copy '{candidate.name}': {exc}")
        return False

    if not dest_path.is_file():
        logger.error("Verification failed: destination missing after copy: %s", dest_path)
        print(f"[ERROR] Destination missing after copy for '{candidate.name}'.")
        return False

    dst_size = dest_path.stat().st_size
    dst_hash = _sha256_file(dest_path)
    if dst_size != src_size or dst_hash != src_hash:
        dest_path.unlink(missing_ok=True)
        logger.error(
            "Verification failed for %s -> %s (size %d!=%d or hash mismatch); keeping source.",
            candidate,
            dest_path,
            src_size,
            dst_size,
        )
        print(f"[ERROR] Integrity check failed for '{candidate.name}'; source retained.")
        return False

    try:
        candidate.unlink()
    except OSError as exc:
        logger.warning(
            "Copied and verified %s -> %s, but failed to delete source %s: %s",
            candidate,
            dest_path,
            candidate,
            exc,
        )
        print(f"[WARN] Relocated '{candidate.name}', but could not remove source: {exc}")

    return True


def _resolve_single_target_root(
    *,
    root_dir: Path | None,
    project: str | None,
    config_path: Path | None,
) -> tuple[Path, dict[str, Any], Path | None, dict[str, Any]]:
    """Resolve one target project root and merged GDT config without multi-root ambiguity."""
    registry_file = resolve_registry_path(root_dir=root_dir, config_path=config_path)
    registry_data: dict[str, Any] = {}
    if registry_file is not None:
        with registry_file.open("rb") as handle:
            registry_data = tomllib.load(handle)

    toml_default_project = resolve_default_project(registry_data)
    effective_project = (
        project if project is not None else (None if root_dir is not None else toml_default_project)
    )

    target_root = resolve_project_root(
        root_dir=root_dir,
        project=effective_project or DEFAULT_PROJECT_NAME
        if root_dir is None
        else effective_project,
        config_path=config_path,
    )
    cfg = load_gdt_config(
        root_dir=target_root,
        config_path=config_path,
        project=effective_project,
    )
    return target_root, cfg, registry_file, registry_data


def _resolve_download_anchor_root(target_root: Path, registry_file: Path | None) -> Path:
    """Resolve the anchor root used to evaluate relative download_dir paths."""
    if registry_file is not None:
        return registry_file.resolve().parent
    pkg_cfg_root = resolve_workspace_root(start_dir=Path(__file__).resolve())
    if (pkg_cfg_root / GDT_REGISTRY_FILENAME).is_file():
        return pkg_cfg_root
    return target_root


def _section_download_dir(mapping: dict[str, Any], section: str) -> str | None:
    """Return a non-empty download_dir string from mapping[section], or None."""
    sub = mapping.get(section)
    if isinstance(sub, dict) and sub.get("download_dir"):
        return str(sub["download_dir"])
    return None


def _extract_raw_download_dir(
    cfg: dict[str, Any],
    registry_data: dict[str, Any],
    default_dl: str,
) -> str:
    """Select the highest-precedence download_dir from merged config and registry data."""
    cfg_si = _section_download_dir(cfg, "script_importer")
    if cfg_si is not None:
        return cfg_si

    ws_dl = cfg.get("workspace", {}).get("download_dir")
    if ws_dl and ws_dl != default_dl:
        return str(ws_dl)

    if registry_data:
        reg_dl = _section_download_dir(registry_data, "script_importer") or _section_download_dir(
            registry_data, "workspace"
        )
        if reg_dl is not None:
            return reg_dl

    return str(cfg.get("workspace", {}).get("download_dir", default_dl))


def _resolve_shared_download_dir(
    target_root: Path,
    cfg: dict[str, Any],
    registry_file: Path | None,
    registry_data: dict[str, Any],
) -> Path:
    """Resolve the single shared downloads folder from gen_desk_tools.toml / GDT config."""
    anchor_root = _resolve_download_anchor_root(target_root, registry_file)
    default_dl = DEFAULT_GDT_CONFIG["workspace"]["download_dir"]
    raw_dl = _extract_raw_download_dir(cfg, registry_data, default_dl)
    effective_cfg = {
        **cfg,
        "workspace": {
            **cfg.get("workspace", {}),
            "download_dir": raw_dl,
        },
    }
    return resolve_operational_dir(anchor_root, effective_cfg, "download_dir", default_dl)


def _resolve_gtemp_dir(
    cfg: dict[str, Any],
    explicit_root: Path | None,
) -> Path:
    """Resolve the destination directory for gtemp/ scratch headers.

    When explicit_root (--root) is passed, gtemp/ stays anchored under that root.
    Otherwise, use configured workspace.gtemp_dir (defaulting to
    C:/gen_desk_local/gtemp, then tempfile.gettempdir() if unset).
    """
    if explicit_root is not None:
        return (explicit_root / "gtemp").resolve()

    ws = cfg.get("workspace", {})
    raw_gtemp = ws.get("gtemp_dir") if isinstance(ws, dict) else None
    if raw_gtemp and str(raw_gtemp).strip() and str(raw_gtemp).strip() != "gtemp":
        return Path(str(raw_gtemp)).expanduser().resolve()

    if DEFAULT_GTEMP_DIR.parent.exists():
        return DEFAULT_GTEMP_DIR.resolve()
    return Path(tempfile.gettempdir()).resolve()


def _reroute_gtemp_destination(
    dest_path: Path,
    resolved_root: Path,
    gtemp_dir: Path,
) -> tuple[Path, bool]:
    """Reroute destinations under <root>/gtemp/ into gtemp_dir with traversal guard."""
    rel_posix = to_posix_rel(dest_path, resolved_root)
    if not (rel_posix == "gtemp" or rel_posix.startswith("gtemp/")):
        return dest_path, False

    sub_rel = rel_posix.removeprefix("gtemp/").lstrip("/")
    if not sub_rel or sub_rel == "gtemp":
        return gtemp_dir, True

    candidate = (gtemp_dir / sub_rel).resolve()
    ensure_within_root(candidate, gtemp_dir)
    return candidate, True


def _handle_unparseable_candidate(
    candidate: Path,
    download_dir_display: str,
    *,
    clean: bool,
    force: bool,
    no_prompts: bool,
    quiet: bool,
    logger: logging.Logger,
) -> bool:
    """Skip or purge a staged file lacking valid routing headers.

    Returns:
        True if the unparseable candidate was deleted, False otherwise.
    """
    if not clean:
        logger.info("Skipping %s: Missing valid metadata headers.", candidate.name)
        if not quiet:
            print(f"Skipping {candidate.name}: Missing valid metadata headers.")
        return False

    confirmed = force or (
        not no_prompts
        and prompt_yes_no(
            f"Delete unparseable file '{candidate.name}' from {download_dir_display}/?"
        )
    )
    if confirmed:
        candidate.unlink(missing_ok=True)
        logger.info("PURGED: %s", candidate.name)
        if not quiet:
            print(f"Purged: {candidate.name}")
        return True
    return False


def _relocate_candidate(
    candidate: Path,
    dest_path: Path,
    root_dir: Path,
    cfg: dict[str, Any],
    *,
    force: bool,
    is_gtemp: bool = False,
    no_prompts: bool,
    quiet: bool,
    logger: logging.Logger,
) -> str | None:
    """Apply Safe Backup / overwrite policy and copy -> verify -> delete candidate."""
    if dest_path.is_file() and not is_gtemp:
        if is_protected_domain(dest_path, root_dir, cfg):
            # Protected domains always receive a Safe Backup, even under --force
            create_safe_backup(dest_path, root_dir, cfg, logger=logger)
        elif not force:
            if no_prompts or not prompt_yes_no(f"Overwrite destination '{dest_path.name}'?"):
                logger.info("Skipped relocation: %s", candidate.name)
                if not quiet:
                    print(f"Skipped relocation: {candidate.name}")
                return None

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if not _copy_verify_and_delete(candidate, dest_path, logger):
        return None

    rel_dest = dest_path.as_posix() if is_gtemp else to_posix_rel(dest_path, root_dir)
    logger.info("FILE_CREATED: %s", rel_dest)
    return rel_dest


def _process_candidates(
    candidates: list[Path],
    resolved_root: Path,
    cfg: dict[str, Any],
    download_dir_display: str,
    *,
    gtemp_dir: Path,
    force: bool,
    clean: bool,
    no_prompts: bool,
    quiet: bool,
    logger: logging.Logger,
) -> tuple[list[str], list[str]]:
    """Parse, validate, relocate, or purge all staged candidate files.

    Returns:
        Tuple of ``(moved_files, purged_files)`` relative/filename lists.
    """
    moved_files: list[str] = []
    purged_files: list[str] = []
    for candidate in candidates:
        target_name, dest_path = parse_metadata_header(candidate, resolved_root)
        if not target_name or not dest_path:
            if _handle_unparseable_candidate(
                candidate,
                download_dir_display,
                clean=clean,
                force=force,
                no_prompts=no_prompts,
                quiet=quiet,
                logger=logger,
            ):
                purged_files.append(candidate.name)
            continue

        dest_path, is_gtemp = _reroute_gtemp_destination(dest_path, resolved_root, gtemp_dir)
        rel_dest = _relocate_candidate(
            candidate,
            dest_path,
            resolved_root,
            cfg,
            force=force or is_gtemp,
            is_gtemp=is_gtemp,
            no_prompts=no_prompts,
            quiet=quiet,
            logger=logger,
        )
        if rel_dest is not None:
            moved_files.append(rel_dest)
    return moved_files, purged_files


def _list_intake_candidates(download_dir: Path) -> list[Path]:
    """Return sorted visible files staged inside download_dir."""
    return sorted(
        item for item in download_dir.iterdir() if item.is_file() and not item.name.startswith(".")
    )


def _emit_intake_summary(
    moved_files: list[str],
    purged_files: list[str],
    *,
    quiet: bool,
) -> None:
    """Print relocated and purged file summary to stdout unless quiet mode is active."""
    if quiet:
        return
    if moved_files:
        print("Intake completed successfully. Relocated files:")
        for moved in moved_files:
            print(f"  -> {moved}")
    if purged_files:
        print(f"Purged {len(purged_files)} unparseable file(s):")
        for purged in purged_files:
            print(f"  x {purged}")
    if not moved_files and not purged_files:
        print("No files were relocated.")


def run_intake(
    *,
    force: bool = False,
    clean: bool = False,
    no_prompts: bool = False,
    verbose: bool = False,
    debug: bool = False,
    quiet: bool = False,
    root_dir: Path | None = None,
    project: str | None = None,
    config_path: Path | None = None,
) -> int:
    """Execute the script importer intake pipeline and return a POSIX exit code."""
    try:
        resolved_root, cfg, registry_file, registry_data = _resolve_single_target_root(
            root_dir=root_dir,
            project=project,
            config_path=config_path,
        )
    except Exception as exc:
        print(f"[ERROR] Failed to resolve GDT project/configuration: {exc}", file=sys.stderr)
        return 1

    logger = setup_tool_logger(
        "gd-import",
        resolved_root,
        cfg,
        verbose=verbose,
        debug=debug,
        quiet=quiet,
    )
    download_dir = _resolve_shared_download_dir(resolved_root, cfg, registry_file, registry_data)
    download_dir_display = download_dir.as_posix()
    gtemp_dir = _resolve_gtemp_dir(cfg, explicit_root=root_dir)

    if not download_dir.is_dir():
        logger.error("Download directory not found at %s", download_dir)
        print(f"Error: Download directory not found at {download_dir}", file=sys.stderr)
        return 1

    candidates = _list_intake_candidates(download_dir)
    if not candidates:
        if not quiet:
            print(f"No intake candidates found in {download_dir_display}/.")
        return 0

    moved_files, purged_files = _process_candidates(
        candidates,
        resolved_root,
        cfg,
        download_dir_display,
        gtemp_dir=gtemp_dir,
        force=force,
        clean=clean,
        no_prompts=no_prompts,
        quiet=quiet,
        logger=logger,
    )
    _emit_intake_summary(moved_files, purged_files, quiet=quiet)
    return 0
