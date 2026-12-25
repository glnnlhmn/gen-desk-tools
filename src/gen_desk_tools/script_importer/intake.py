"""Path: src/gen_desk_tools/script_importer/intake.py

Hermetic file intake orchestrator for GenDesk Script Importer (gd-import / gsi).

Operational Role:
    Resolves a single target project root using default_project from
    gen_desk_tools.toml (falling back to DEFAULT_PROJECT_NAME only when omitted),
    locates the single shared downloads directory from gen_desk_tools.toml / GDT
    config, supports standalone -c/--clean mode (prompts once for all visible
    files unless -f is passed, shuts down importing), supports -n/--dry-run
    preview mode without mutating disk or prompting, routes gtemp/ headers to
    the configured gtemp_dir (defaulting to C:/gen_desk_local/gtemp unless an
    explicit --root is provided), resolves intra-batch destination collisions
    using st_mtime_ns (newest wins; exact timestamp ties are blocked and left
    in downloads), enforces mandatory Safe Backups on protected domains
    (skipping backups and overwrite prompts for gtemp/ scratch items), supports
    --no-prompts and -q/--quiet execution, and relocates staged files across
    drives/roots via copy -> verify -> delete.

Functions:
    run_intake: Execute the end-to-end shared-download intake or cleanup workflow.
"""

from __future__ import annotations

import hashlib
import logging
import os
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

__version__ = "1.1.0+build.16"

__all__ = [
    "run_intake",
]

DEFAULT_GTEMP_DIR = Path("C:/gen_desk_local/gtemp")
PARTIAL_DOWNLOAD_SUFFIXES: frozenset[str] = frozenset({".crdownload", ".part", ".tmp"})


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
    Otherwise, use configured workspace.gtemp_dir (expanding env vars and ~),
    then $GEN_DESK_LOCAL_ROOT/gtemp, then DEFAULT_GTEMP_DIR if its parent exists,
    and finally tempfile.gettempdir().
    """
    if explicit_root is not None:
        return (explicit_root / "gtemp").resolve()

    ws = cfg.get("workspace", {})
    raw_gtemp = ws.get("gtemp_dir") if isinstance(ws, dict) else None
    if raw_gtemp and str(raw_gtemp).strip() and str(raw_gtemp).strip() != "gtemp":
        return Path(os.path.expandvars(str(raw_gtemp))).expanduser().resolve()

    env_local_root = os.environ.get("GEN_DESK_LOCAL_ROOT", "").strip()
    if env_local_root:
        return (Path(os.path.expandvars(env_local_root)).expanduser() / "gtemp").resolve()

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


def _preview_clean_download_dir(
    candidates: list[Path],
    download_dir_display: str,
    *,
    quiet: bool,
    logger: logging.Logger,
) -> list[str]:
    """Log and print a dry-run preview for standalone -c/--clean mode."""
    logger.info(
        "DRY_RUN clean: would delete %d file(s) from %s/.",
        len(candidates),
        download_dir_display,
    )
    if not quiet:
        print(f"[DRY RUN] Would delete {len(candidates)} file(s) from {download_dir_display}/:")
        for candidate in candidates:
            print(f"  x {candidate.name}")
    return []


def _delete_staged_files(
    candidates: list[Path],
    download_dir_display: str,
    *,
    verbose: bool,
    quiet: bool,
    logger: logging.Logger,
) -> list[str]:
    """Unlink staged candidate files and emit an optional summary."""
    deleted: list[str] = []
    for candidate in candidates:
        candidate.unlink(missing_ok=True)
        logger.info("PURGED: %s", candidate.name)
        deleted.append(candidate.name)

    if not quiet:
        print(f"Cleaned {len(deleted)} file(s) from {download_dir_display}/:")
        if verbose:
            for name in deleted:
                print(f"  x {name}")
    return deleted


def _clean_download_dir(
    candidates: list[Path],
    download_dir_display: str,
    *,
    force: bool,
    dry_run: bool = False,
    no_prompts: bool,
    verbose: bool,
    quiet: bool,
    logger: logging.Logger,
) -> list[str]:
    """Delete all visible staged files in download_dir with a single prompt.

    Returns:
        List of deleted filenames (empty when cancelled or under dry_run).
    """
    if dry_run:
        return _preview_clean_download_dir(
            candidates,
            download_dir_display,
            quiet=quiet,
            logger=logger,
        )

    count = len(candidates)
    names = ", ".join(c.name for c in candidates)
    prompt_msg = f"Delete all {count} file(s) from {download_dir_display}/ ({names})?"
    confirmed = force or (not no_prompts and prompt_yes_no(prompt_msg))
    if not confirmed:
        logger.info("Clean cancelled: kept %d file(s) in %s/.", count, download_dir_display)
        if not quiet:
            print("Clean cancelled. No files were deleted.")
        return []

    return _delete_staged_files(
        candidates,
        download_dir_display,
        verbose=verbose,
        quiet=quiet,
        logger=logger,
    )


def _handle_unparseable_candidate(
    candidate: Path,
    *,
    quiet: bool,
    logger: logging.Logger,
) -> None:
    """Log and optionally print a skip notice for a file lacking valid routing headers."""
    logger.info("Skipping %s: Missing valid metadata headers.", candidate.name)
    if not quiet:
        print(f"Skipping {candidate.name}: Missing valid metadata headers.")


def _group_entries_by_destination(
    entries: list[tuple[Path, Path, bool]],
) -> dict[str, list[tuple[Path, Path, bool]]]:
    """Group parsed intake entries by normalized resolved destination path."""
    grouped: dict[str, list[tuple[Path, Path, bool]]] = {}
    for entry in entries:
        dest_key = os.path.normcase(str(entry[1].resolve()))
        grouped.setdefault(dest_key, []).append(entry)
    return grouped


def _log_collision_tie(
    dest_path: Path,
    tied_entries: list[tuple[Path, Path, bool]],
    *,
    quiet: bool,
    logger: logging.Logger,
) -> None:
    """Log and optionally print an intra-batch timestamp-tie collision error."""
    tied_names = ", ".join(entry[0].name for entry in tied_entries)
    logger.error(
        "Collision for %s: identical timestamp on [%s]; skipping all.",
        dest_path,
        tied_names,
    )
    if not quiet:
        print(
            f"[ERROR] Intra-batch collision for '{dest_path.name}': "
            f"identical timestamps ({tied_names}). Left in downloads."
        )


def _log_collision_winner(
    dest_path: Path,
    winner: tuple[Path, Path, bool],
    group: list[tuple[Path, Path, bool]],
    *,
    quiet: bool,
    logger: logging.Logger,
) -> None:
    """Log and optionally print the winning newest duplicate and skipped older files."""
    older_names = ", ".join(entry[0].name for entry in group if entry[0] != winner[0])
    logger.warning(
        "Duplicate destination %s: importing newest '%s', skipping older [%s].",
        dest_path,
        winner[0].name,
        older_names,
    )
    if not quiet:
        print(
            f"[WARN] Duplicate destination '{dest_path.name}': importing newest "
            f"'{winner[0].name}'; skipped older ({older_names}). "
            "Run 'gd-import -c' to clean downloads."
        )


def _select_collision_winner(
    group: list[tuple[Path, Path, bool]],
    *,
    quiet: bool,
    logger: logging.Logger,
) -> tuple[Path, Path, bool] | None:
    """Select the newest candidate by st_mtime_ns or return None on an exact timestamp tie."""
    stamped = [(entry, entry[0].stat().st_mtime_ns) for entry in group]
    max_mtime = max(mtime for _, mtime in stamped)
    newest = [entry for entry, mtime in stamped if mtime == max_mtime]
    dest_path = group[0][1]

    if len(newest) > 1:
        _log_collision_tie(dest_path, newest, quiet=quiet, logger=logger)
        return None

    winner = newest[0]
    _log_collision_winner(dest_path, winner, group, quiet=quiet, logger=logger)
    return winner


def _resolve_batch_collisions(
    entries: list[tuple[Path, Path, bool]],
    *,
    quiet: bool,
    logger: logging.Logger,
) -> tuple[list[tuple[Path, Path, bool]], bool]:
    """Resolve intra-batch destination collisions using st_mtime_ns.

    When multiple staged files target the same normalized destination path:
    - If a single candidate has the newest modification time, select it and
      skip the older duplicate(s), leaving them in download_dir.
    - If two or more newest candidates share the exact same st_mtime_ns,
      block all tied candidates for that destination and flag a collision.

    Returns:
        Tuple of ``(selected_entries, has_collision)``.
    """
    grouped = _group_entries_by_destination(entries)
    selected: list[tuple[Path, Path, bool]] = []
    has_collision = False

    for group in grouped.values():
        if len(group) == 1:
            selected.append(group[0])
            continue

        winner = _select_collision_winner(group, quiet=quiet, logger=logger)
        if winner is None:
            has_collision = True
        else:
            selected.append(winner)

    return selected, has_collision


def _preview_relocation(
    candidate: Path,
    dest_path: Path,
    root_dir: Path,
    *,
    is_gtemp: bool,
    quiet: bool,
    logger: logging.Logger,
) -> str:
    """Log and print a dry-run preview line without modifying disk or prompting."""
    rel_dest = dest_path.as_posix() if is_gtemp else to_posix_rel(dest_path, root_dir)
    action = "overwrite" if dest_path.is_file() else "move"
    logger.info("DRY_RUN %s: %s -> %s", action.upper(), candidate.name, rel_dest)
    if not quiet:
        print(f"[DRY RUN] Would {action}: {candidate.name} -> {rel_dest}")
    return rel_dest


def _apply_overwrite_policy(
    candidate: Path,
    dest_path: Path,
    root_dir: Path,
    cfg: dict[str, Any],
    *,
    force: bool,
    is_gtemp: bool,
    no_prompts: bool,
    quiet: bool,
    logger: logging.Logger,
) -> bool:
    """Enforce Safe Backup on protected domains and prompt before non-protected overwrites."""
    if not (dest_path.is_file() and not is_gtemp):
        return True
    if is_protected_domain(dest_path, root_dir, cfg):
        # Protected domains always receive a Safe Backup, even under --force
        create_safe_backup(dest_path, root_dir, cfg, logger=logger)
        return True
    if force:
        return True
    if no_prompts or not prompt_yes_no(f"Overwrite destination '{dest_path.name}'?"):
        logger.info("Skipped relocation: %s", candidate.name)
        if not quiet:
            print(f"Skipped relocation: {candidate.name}")
        return False
    return True


def _relocate_candidate(
    candidate: Path,
    dest_path: Path,
    root_dir: Path,
    cfg: dict[str, Any],
    *,
    force: bool,
    dry_run: bool = False,
    is_gtemp: bool = False,
    no_prompts: bool,
    quiet: bool,
    logger: logging.Logger,
) -> str | None:
    """Apply Safe Backup / overwrite policy and copy -> verify -> delete candidate."""
    if dry_run:
        return _preview_relocation(
            candidate,
            dest_path,
            root_dir,
            is_gtemp=is_gtemp,
            quiet=quiet,
            logger=logger,
        )

    if not _apply_overwrite_policy(
        candidate,
        dest_path,
        root_dir,
        cfg,
        force=force,
        is_gtemp=is_gtemp,
        no_prompts=no_prompts,
        quiet=quiet,
        logger=logger,
    ):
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
    *,
    gtemp_dir: Path,
    force: bool,
    dry_run: bool = False,
    no_prompts: bool,
    quiet: bool,
    logger: logging.Logger,
) -> tuple[list[str], bool]:
    """Parse, resolve intra-batch collisions, and relocate or preview staged candidates.

    Returns:
        Tuple of ``(moved_files, has_collision)``.
    """
    moved_files: list[str] = []
    parsed_entries: list[tuple[Path, Path, bool]] = []

    # --- Pass 1: Parse headers and skip unparseable files ---
    for candidate in candidates:
        target_name, dest_path = parse_metadata_header(candidate, resolved_root)
        if not target_name or not dest_path:
            _handle_unparseable_candidate(candidate, quiet=quiet, logger=logger)
            continue

        dest_path, is_gtemp = _reroute_gtemp_destination(dest_path, resolved_root, gtemp_dir)
        parsed_entries.append((candidate, dest_path, is_gtemp))

    # --- Pass 2: Resolve intra-batch collisions before writing ---
    selected_entries, has_collision = _resolve_batch_collisions(
        parsed_entries,
        quiet=quiet,
        logger=logger,
    )

    # --- Pass 3: Relocate or preview winning candidates ---
    for candidate, dest_path, is_gtemp in selected_entries:
        rel_dest = _relocate_candidate(
            candidate,
            dest_path,
            resolved_root,
            cfg,
            force=force or is_gtemp,
            dry_run=dry_run,
            is_gtemp=is_gtemp,
            no_prompts=no_prompts,
            quiet=quiet,
            logger=logger,
        )
        if rel_dest is not None:
            moved_files.append(rel_dest)

    return moved_files, has_collision


def _list_intake_candidates(
    download_dir: Path,
    *,
    logger: logging.Logger | None = None,
) -> list[Path]:
    """Return sorted visible files in download_dir, ignoring partial downloads and subdirs."""
    candidates: list[Path] = []
    for item in sorted(download_dir.iterdir()):
        if item.name.startswith("."):
            continue
        if item.is_dir():
            if logger is not None:
                logger.info("Ignoring subdirectory (not traversed): %s/", item.name)
            continue
        if item.suffix.lower() in PARTIAL_DOWNLOAD_SUFFIXES:
            if logger is not None:
                logger.info("Ignoring active partial download: %s", item.name)
            continue
        candidates.append(item)
    return candidates


def _emit_intake_summary(
    moved_files: list[str],
    *,
    dry_run: bool = False,
    quiet: bool,
) -> None:
    """Print relocated or dry-run file summary to stdout unless quiet mode is active."""
    if quiet:
        return
    if dry_run:
        if moved_files:
            print(f"[DRY RUN] Planned {len(moved_files)} relocation(s). No files were modified.")
        else:
            print("[DRY RUN] No files would be relocated.")
        return
    if moved_files:
        print("Intake completed successfully. Relocated files:")
        for moved in moved_files:
            print(f"  -> {moved}")
    else:
        print("No files were relocated.")


def run_intake(
    *,
    force: bool = False,
    clean: bool = False,
    dry_run: bool = False,
    no_prompts: bool = False,
    verbose: bool = False,
    debug: bool = False,
    quiet: bool = False,
    root_dir: Path | None = None,
    project: str | None = None,
    config_path: Path | None = None,
) -> int:
    """Execute the script importer intake or standalone clean pipeline."""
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

    candidates = _list_intake_candidates(download_dir, logger=logger)
    if not candidates:
        if not quiet:
            print(f"No intake candidates found in {download_dir_display}/.")
        return 0

    if clean:
        _clean_download_dir(
            candidates,
            download_dir_display,
            force=force,
            dry_run=dry_run,
            no_prompts=no_prompts,
            verbose=verbose,
            quiet=quiet,
            logger=logger,
        )
        return 0

    moved_files, has_collision = _process_candidates(
        candidates,
        resolved_root,
        cfg,
        gtemp_dir=gtemp_dir,
        force=force,
        dry_run=dry_run,
        no_prompts=no_prompts,
        quiet=quiet,
        logger=logger,
    )
    _emit_intake_summary(moved_files, dry_run=dry_run, quiet=quiet)
    return 1 if has_collision else 0
