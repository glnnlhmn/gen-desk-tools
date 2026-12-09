"""Path: src/gen_desk_tools/readme_gen/generator.py

Package README.md rendering, auto-discovery, manifest sync, hash protection, and execution engine.

Operational Role:
    Auto-discovers Python subpackages under src/ (excluding top-level package roots
    such as src/<pkg>/ to protect hand-authored overviews), overlays optional overrides
    from config/readme_gen.toml or GDT config, supports syncing the manifest on disk
    via --sync-manifest, resolves exact or prefix-scoped targets, renders standardized
    Markdown with an embedded SHA-256 integrity tag, skips unchanged files unless
    -f/--force is set, auto-updates unmodified generated files, honors --no-prompts
    in non-interactive runs, and prompts before overwriting hand-edited READMEs.

Functions:
    compute_content_hash: Compute a short SHA-256 digest for rendered Markdown.
    is_unmodified_generated_readme: Check whether an existing README matches its embedded hash.
    load_package_definitions: Load package metadata entries from a TOML manifest.
    discover_packages: Auto-discover Python subpackages under src/ and overlay manifest overrides.
    sync_manifest_file: Write or update a readme_gen.toml manifest from discovered packages.
    resolve_target_packages: Filter by alias/prefix or synthesize an unlisted directory entry.
    generate_package_readme: Render Markdown README content with an embedded hash tag.
    prompt_overwrite: Prompt the operator for yes/no/all/quit overwrite confirmation.
    run: Execute the end-to-end README generation workflow.
"""

from __future__ import annotations

import hashlib
import logging
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

from gen_desk_tools.core.backup import atomic_write_text
from gen_desk_tools.core.config import load_gdt_config, resolve_project_root
from gen_desk_tools.core.logging import setup_tool_logger
from gen_desk_tools.core.workspace import MANDATORY_EXCLUSIONS, resolve_workspace_root
from gen_desk_tools.readme_gen.parser import extract_module_metadata

__version__ = "1.1.0+build.1"

__all__ = [
    "DEFAULT_PACKAGES_REL_PATH",
    "SCOPE_ALIASES",
    "compute_content_hash",
    "discover_packages",
    "generate_package_readme",
    "is_unmodified_generated_readme",
    "load_package_definitions",
    "prompt_overwrite",
    "resolve_target_packages",
    "run",
    "sync_manifest_file",
]

DEFAULT_PACKAGES_REL_PATH = Path("config/readme_gen.toml")

SCOPE_ALIASES: dict[str, str] = {
    "gda": "src/gda",
    "cli": "src/cli",
    "gdt": "src/gen_desk_tools",
    "gen_desk_tools": "src/gen_desk_tools",
    "system": "src/system",
    "gen_desk": "src/gen_desk",
}

_HASH_TAG_RE = re.compile(r"\n<!-- gdrm-hash: ([0-9a-f]{16}) -->\n?\Z")


def compute_content_hash(body: str) -> str:
    """Return a 16-character SHA-256 hex digest for a rendered README body."""
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def is_unmodified_generated_readme(content: str) -> bool:
    """Return True if content ends with a valid gdrm-hash matching its preceding body."""
    normalized = content.replace("\r\n", "\n")
    match = _HASH_TAG_RE.search(normalized)
    if not match:
        return False
    body = normalized[: match.start()]
    return compute_content_hash(body) == match.group(1)


def load_package_definitions(packages_file: Path) -> tuple[str | None, list[dict[str, Any]]]:
    """Load optional default_root and package entries from a TOML manifest.

    Raises:
        FileNotFoundError: If packages_file does not exist.
    """
    if not packages_file.is_file():
        raise FileNotFoundError(f"Package manifest not found: {packages_file}")

    with packages_file.open("rb") as handle:
        data: dict[str, Any] = tomllib.load(handle)

    default_root = data.get("default_root")
    packages: list[dict[str, Any]] = list(data.get("packages", []))
    return (str(default_root) if default_root is not None else None), packages


def _synthesize_package_entry(pkg_dir: Path, root_path: Path) -> dict[str, Any]:
    """Build a default package metadata entry from a directory's __init__.py."""
    rel_posix = pkg_dir.relative_to(root_path).as_posix()
    init_file = pkg_dir / "__init__.py"
    role = "Architectural subsystem package."
    if init_file.is_file():
        meta = extract_module_metadata(init_file)
        if meta["description"] != "No description available.":
            role = meta["description"]

    parts = Path(rel_posix).parts
    if len(parts) >= 2 and parts[0] == "src":
        test_rel = Path("tests", f"test_{parts[1]}", *(f"test_{p}" for p in parts[2:])).as_posix()
    else:
        test_rel = f"tests/test_{pkg_dir.name}"

    return {
        "path": rel_posix,
        "title": f"Package Documentation ({rel_posix})",
        "role": role,
        "test_path": test_rel,
        "quality_gate": ">= 95.0% Statement & Branch Coverage",
    }


def _index_manifest_overrides(
    manifest_packages: list[dict[str, Any]] | None,
) -> dict[str, dict[str, Any]]:
    """Index manifest package overrides by normalized POSIX path."""
    indexed: dict[str, dict[str, Any]] = {}
    for pkg in manifest_packages or []:
        if "path" in pkg:
            norm_path = str(pkg["path"]).replace("\\", "/").rstrip("/")
            indexed[norm_path] = {**pkg, "path": norm_path}
    return indexed


def _is_excluded_path(rel_parts: tuple[str, ...]) -> bool:
    """Return True when any path segment is hidden or in MANDATORY_EXCLUSIONS."""
    return any(part in MANDATORY_EXCLUSIONS or part.startswith(".") for part in rel_parts)


def _is_package_root(rel_path: str) -> bool:
    """Return True when rel_path is a top-level package root (e.g. 'src/<pkg>')."""
    norm = rel_path.strip().replace("\\", "/").rstrip("/")
    parts = Path(norm).parts
    return len(parts) == 2 and parts[0] == "src"


def discover_packages(
    root_path: Path,
    manifest_packages: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Discover Python subpackages under src/ and merge with optional manifest overrides.

    Top-level package roots (e.g. ``src/<pkg>``) are excluded so hand-authored
    package overview READMEs are never overwritten or added to synced manifests.
    """
    overrides = _index_manifest_overrides(manifest_packages)
    discovered: dict[str, dict[str, Any]] = {}
    src_dir = root_path / "src"
    if src_dir.is_dir():
        for init_file in sorted(src_dir.rglob("__init__.py")):
            if _is_excluded_path(init_file.relative_to(root_path).parts):
                continue
            pkg_dir = init_file.parent
            rel_posix = pkg_dir.relative_to(root_path).as_posix()
            if _is_package_root(rel_posix):
                continue
            base = _synthesize_package_entry(pkg_dir, root_path)
            if rel_posix in overrides:
                base.update(overrides[rel_posix])
            discovered[rel_posix] = base

    # Preserve any manifest-only subpackage entries not yet present under src/
    for path_key, entry in overrides.items():
        if _is_package_root(path_key):
            continue
        discovered.setdefault(path_key, entry)

    return [discovered[key] for key in sorted(discovered)]


def _toml_escape(value: str) -> str:
    """Escape a string value for safe double-quoted TOML serialization."""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def sync_manifest_file(manifest_path: Path, packages: list[dict[str, Any]]) -> Path:
    """Write or update a readme_gen.toml manifest from discovered/merged packages."""
    lines: list[str] = [
        f"# Path: {manifest_path.as_posix()}",
        "# Auto-synced by gen_desk_tools.readme_gen (gd-readme --sync-manifest).",
        "",
    ]
    for pkg in packages:
        lines.extend(
            [
                "[[packages]]",
                f'path = "{_toml_escape(str(pkg.get("path", "")))}"',
                f'title = "{_toml_escape(str(pkg.get("title", "")))}"',
                f'role = "{_toml_escape(str(pkg.get("role", "")))}"',
                f'test_path = "{_toml_escape(str(pkg.get("test_path", "")))}"',
                f'quality_gate = "{_toml_escape(str(pkg.get("quality_gate", "")))}"',
                "",
            ]
        )
    atomic_write_text(manifest_path, "\n".join(lines))
    return manifest_path


def resolve_target_packages(
    all_packages: list[dict[str, Any]],
    root_path: Path,
    target: str | None = None,
) -> list[dict[str, Any]]:
    """Filter configured packages by alias/prefix, or synthesize an entry for a directory.

    Supports short subsystem aliases ('gda', 'cli', 'gdt', 'system', 'gen_desk')
    and directory prefixes ('src', 'src/gda/model').

    Raises:
        FileNotFoundError: If target matches neither configured packages nor a directory.
    """
    if not target:
        return all_packages

    raw_norm = target.strip().replace("\\", "/").rstrip("/")
    target_norm = SCOPE_ALIASES.get(raw_norm.lower(), raw_norm)

    # --- Exact or Prefix Match Against Configured Manifest ---
    matched = [
        pkg
        for pkg in all_packages
        if pkg.get("path") == target_norm or str(pkg.get("path", "")).startswith(f"{target_norm}/")
    ]
    if matched:
        return matched

    # --- Fallback: Synthesize Entry for Unlisted Existing Directory ---
    candidate = Path(target_norm)
    resolved_dir = candidate if candidate.is_absolute() else root_path / target_norm
    if resolved_dir.is_dir():
        return [
            {
                "path": target_norm,
                "title": f"Package Documentation ({target_norm})",
                "role": "Architectural subsystem package.",
                "test_path": f"tests/test_{Path(target_norm).name}",
                "quality_gate": ">= 95.0% Statement & Branch Coverage",
            }
        ]

    raise FileNotFoundError(f"Target package '{target}' not found in configuration or filesystem.")


def _render_subpackages_section(pkg_dir: Path) -> list[str]:
    """Build the Markdown Subpackages section for child directories inside pkg_dir."""
    subdirs = sorted(
        d for d in pkg_dir.iterdir() if d.is_dir() and not d.name.startswith((".", "_"))
    )
    if not subdirs:
        return []

    lines: list[str] = ["## Subpackages"]
    for subdir in subdirs:
        init_file = subdir / "__init__.py"
        desc = "Subpackage domain entities and enumerations."
        if init_file.is_file():
            meta = extract_module_metadata(init_file)
            if meta["description"] != "No description available.":
                desc = meta["description"]

        link_label = (
            f"[{subdir.name}/]({subdir.name}/README.md)"
            if (subdir / "README.md").is_file()
            else f"`{subdir.name}/`"
        )
        lines.append(f"- **{link_label}**: {desc}")

    lines.append("")
    return lines


def _format_markdown_table(
    headers: tuple[str, ...],
    rows: list[tuple[str, ...]],
) -> list[str]:
    """Render a left-aligned Markdown table with columns padded to max cell width."""
    widths = [max(len(headers[i]), 4, *(len(row[i]) for row in rows)) for i in range(len(headers))]
    header_line = "| " + " | ".join(headers[i].ljust(widths[i]) for i in range(len(headers))) + " |"
    sep_line = "| " + " | ".join(":" + "-" * (widths[i] - 1) for i in range(len(headers))) + " |"
    body_lines = [
        "| " + " | ".join(row[i].ljust(widths[i]) for i in range(len(headers))) + " |"
        for row in rows
    ]
    return [header_line, sep_line, *body_lines]


def generate_package_readme(pkg_info: dict[str, Any], root_path: Path) -> str:
    """Render standardized Markdown README.md content with an embedded SHA-256 tag."""
    pkg_dir = root_path / pkg_info["path"]
    py_files = sorted(
        f for f in pkg_dir.glob("*.py") if f.is_file() and not f.name.startswith((".", "__"))
    )

    # --- Header & Quality Gate ---
    lines: list[str] = [
        f"<!--Path: {pkg_info['path']}/README.md-->",
        f"# {pkg_info['title']}",
        "",
        "## Architectural Role",
        pkg_info["role"],
        "",
        "## Quality Gate & Verification Status",
        f"- **Quality Gate:** {pkg_info['quality_gate']}",
        f"- **Verification Suite:** `{pkg_info['test_path']}/`",
        (
            "- **Operational Invariant:** In-memory verification, "
            "hermetic test isolation, zero warnings."
        ),
        "",
    ]

    # --- Optional Subpackages & Module Table ---
    lines.extend(_render_subpackages_section(pkg_dir))
    if py_files:
        table_rows: list[tuple[str, ...]] = []
        for py_file in py_files:
            meta = extract_module_metadata(py_file)
            table_rows.append((f"`{py_file.name}`", f"`{meta['version']}`", meta["description"]))
        lines.extend(["## Module Inventory & Descriptions", ""])
        lines.extend(
            _format_markdown_table(
                ("Module", "Version", "Canonical Description"),
                table_rows,
            )
        )
        lines.append("")

    # --- Public Exports & Integrity Footer ---
    lines.append("## Public Exports & Consumption Contract")
    init_file = pkg_dir / "__init__.py"
    if init_file.is_file():
        init_meta = extract_module_metadata(init_file)
        if init_meta["all_exports"]:
            lines.append(f"Exports: {init_meta['all_exports']}.")
        else:
            lines.append("Modules export public interfaces explicitly declared in `__all__`.")
    else:
        lines.append("Direct submodule imports supported.")

    lines.extend(["", "---", "Generated dynamically by `gen_desk_tools.readme_gen` (`gd-readme`)."])
    body = "\n".join(lines)
    digest = compute_content_hash(body)
    return f"{body}\n<!-- gdrm-hash: {digest} -->\n"


def prompt_overwrite(target_file: Path) -> str:
    """Prompt the operator to overwrite a hand-edited README.md ('y', 'n', 'a', or 'q')."""
    while True:
        try:
            choice = (
                input(
                    f"Hand-edited file '{target_file}' differs. Overwrite? "
                    "[y]es / [n]o / [a]ll / [q]uit: "
                )
                .strip()
                .lower()
            )
        except EOFError:
            return "q"

        if choice in ("y", "yes"):
            return "y"
        if choice in ("n", "no"):
            return "n"
        if choice in ("a", "all"):
            return "a"
        if choice in ("q", "quit"):
            return "q"
        print("Invalid choice. Please enter 'y', 'n', 'a', or 'q'.")


def _decide_readme_action(
    readme_file: Path,
    new_content: str,
    *,
    force: bool,
    no_prompts: bool,
    overwrite_all: bool,
    logger: logging.Logger,
) -> tuple[str, bool]:
    """Decide whether to 'write', 'skip', or 'abort' for a target README.md."""
    if force or not readme_file.is_file():
        return "write", overwrite_all

    existing_content = readme_file.read_text(encoding="utf-8").replace("\r\n", "\n")
    if existing_content == new_content:
        logger.info("[UNCHANGED] %s", readme_file)
        return "skip", overwrite_all

    if overwrite_all or is_unmodified_generated_readme(existing_content):
        return "write", overwrite_all

    if no_prompts:
        logger.info("[SKIP] Non-interactive mode (--no-prompts): %s", readme_file)
        return "skip", overwrite_all

    decision = prompt_overwrite(readme_file)
    if decision == "n":
        logger.info("[SKIP] User declined overwrite: %s", readme_file)
        return "skip", overwrite_all
    if decision == "q":
        logger.warning("[ABORT] Documentation generation cancelled by user.")
        return "abort", overwrite_all
    return "write", (decision == "a")


def _write_package_readmes(
    packages: list[dict[str, Any]],
    root_path: Path,
    *,
    force: bool,
    no_prompts: bool,
    logger: logging.Logger,
) -> int:
    """Render and atomically write subpackage README.md files.

    Top-level package roots (e.g. ``src/<pkg>``) are always skipped even when
    ``force=True`` to protect hand-authored overview documentation.
    """
    overwrite_all = force

    for pkg in packages:
        pkg_path = str(pkg.get("path", ""))
        if _is_package_root(pkg_path):
            logger.info("[SKIP] Protected package root README.md: %s", pkg_path)
            continue

        target_dir = root_path / pkg_path
        if not target_dir.is_dir():
            logger.info("[SKIP] Directory not found: %s", target_dir)
            continue

        readme_file = target_dir / "README.md"
        readme_content = generate_package_readme(pkg, root_path)
        action, overwrite_all = _decide_readme_action(
            readme_file,
            readme_content,
            force=force,
            no_prompts=no_prompts,
            overwrite_all=overwrite_all,
            logger=logger,
        )
        if action == "skip":
            continue
        if action == "abort":
            return 0

        atomic_write_text(readme_file, readme_content)
        logger.info("[OK] Generated: %s", readme_file)

    return 0


def _resolve_manifest_path(
    resolved_root: Path,
    cfg: dict[str, Any],
    packages_config: Path | None = None,
) -> Path:
    """Resolve the active readme_gen.toml path from GDT config or config/ default."""
    if packages_config is not None:
        return packages_config
    readme_cfg = cfg.get("readme_gen", {})
    configured = str(readme_cfg.get("manifest") or readme_cfg.get("config") or "").strip()
    if configured:
        candidate = Path(configured)
        return candidate if candidate.is_absolute() else (resolved_root / candidate)
    return resolved_root / DEFAULT_PACKAGES_REL_PATH


def run(
    target: str | None = None,
    *,
    force: bool = False,
    no_prompts: bool = False,
    verbose: bool = False,
    debug: bool = False,
    quiet: bool = False,
    root_dir: Path | None = None,
    project: str | None = None,
    config_path: Path | None = None,
    packages_config: Path | None = None,
    sync_manifest: bool = False,
) -> int:
    """Execute the dynamic README generation pipeline and return a POSIX exit code."""
    # --- Resolve Workspace, Config & Logger ---
    try:
        resolved_root = resolve_project_root(
            root_dir=root_dir,
            project=project,
            config_path=config_path,
        )
        cfg = load_gdt_config(root_dir=resolved_root, config_path=config_path, project=project)
    except Exception as exc:
        print(f"[ERROR] Failed to load GDT configuration: {exc}", file=sys.stderr)
        return 1

    logger = setup_tool_logger(
        "gd-readme",
        resolved_root,
        cfg,
        verbose=verbose,
        debug=debug,
        quiet=quiet,
    )
    manifest_path = _resolve_manifest_path(resolved_root, cfg, packages_config)

    # --- Load Optional Manifest & Auto-Discover Packages ---
    try:
        manifest_root: str | None = None
        manifest_packages: list[dict[str, Any]] = []
        if packages_config is not None or manifest_path.is_file():
            manifest_root, manifest_packages = load_package_definitions(manifest_path)

        effective_root = (
            resolve_workspace_root(cfg_root=manifest_root, start_dir=resolved_root)
            if root_dir is None
            else resolved_root
        )
        all_packages = discover_packages(effective_root, manifest_packages=manifest_packages)

        if sync_manifest:
            sync_manifest_file(manifest_path, all_packages)
            logger.info("[OK] Synced manifest: %s (%d packages)", manifest_path, len(all_packages))

        packages = resolve_target_packages(all_packages, effective_root, target=target)
    except Exception as exc:
        logger.error("Failed to resolve README targets: %s", exc)
        return 1

    # --- Generate Documentation ---
    logger.info("Beginning automated dynamic README generation...")
    exit_code = _write_package_readmes(
        packages,
        effective_root,
        force=force,
        no_prompts=no_prompts,
        logger=logger,
    )
    logger.info("Dynamic README generation complete.")
    return exit_code
