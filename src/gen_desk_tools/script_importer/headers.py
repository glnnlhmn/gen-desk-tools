"""Path: src/gen_desk_tools/script_importer/headers.py

Multi-format routing header parser for GenDesk Script Importer (gsi).

Operational Role:
    Inspects the first 3 lines of staged candidate files in download/ across
    Python, Markdown (including YAML frontmatter), YAML, JSON, TOML,
    plain-text downloads, and Jupyter Notebook formats to extract canonical
    workspace destination paths while enforcing root containment guards.

    For YAML (.yml, .yaml) and TOML (.toml) files, Line-1 hash-comment
    ``# Path: <relative/path>`` headers take precedence over body ``_path`` /
    ``path`` keys found in lines 1-3 so workflow and config files cannot be
    hijacked by schema keys.

Functions:
    parse_metadata_header: Extract destination filename and resolved workspace path.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from gen_desk_tools.core.workspace import ensure_within_root

__version__ = "1.1.0+build.4"

__all__ = [
    "HEADER_SCAN_LINES",
    "parse_metadata_header",
]

HEADER_SCAN_LINES = 3

_TRAILING_DELIMS_RE = re.compile(r'(?:[\s\-]*-->|[\s\-]*\*/|\s*"""|\s*\x27\x27\x27|--+)\s*$')
_YAML_FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---", re.DOTALL)


def _clean_token(value: str) -> str:
    """Strip trailing comment delimiters, quotes, and surrounding whitespace."""
    return _TRAILING_DELIMS_RE.sub("", value).strip().strip("\"'")


def _extract_first_cell_meta(nb_data: dict[str, Any]) -> tuple[str | None, str | None]:
    """Extract Name and Path header tags from the first 3 lines of the first notebook cell."""
    cells = nb_data.get("cells", [])
    if not cells or cells[0].get("cell_type") not in ("raw", "markdown", "code"):
        return None, None
    first_cell = "".join(cells[0].get("source", []))
    cell_head = "\n".join(first_cell.splitlines()[:HEADER_SCAN_LINES])
    name_m = re.search(r"(?:#|<!--)[ \t]*Name:[ \t]*([^\r\n>\*/]+)", cell_head, re.IGNORECASE)
    path_m = re.search(r"(?:#|<!--)[ \t]*Path:[ \t]*([^\r\n>]+)", cell_head, re.IGNORECASE)
    target_name = name_m.group(1).strip() if name_m else None
    target_path = path_m.group(1).strip() if path_m else None
    return target_name, target_path


def _extract_ipynb_path(content: str) -> tuple[str | None, str | None]:
    """Extract optional name and path from Jupyter Notebook metadata or first cell."""
    nb_data = json.loads(content)
    metadata = nb_data.get("metadata", {})
    target_name = metadata.get("_name") or metadata.get("name") or nb_data.get("_name")
    target_path = metadata.get("_path") or metadata.get("path") or nb_data.get("_path")

    if not target_path:
        cell_name, cell_path = _extract_first_cell_meta(nb_data)
        if not target_name:
            target_name = cell_name
        target_path = cell_path

    return (str(target_name) if target_name else None), (str(target_path) if target_path else None)


def _extract_structured_path(head_block: str) -> tuple[str | None, str | None]:
    """Extract _name/_path keys from JSON, TOML, or YAML header blocks."""
    name_m = re.search(r'["\']?_?name["\']?\s*[:=]\s*["\']?([^"\'\r\n]+)["\']?', head_block)
    path_m = re.search(r'["\']?_?path["\']?\s*[:=]\s*["\']?([^"\'\r\n]+)["\']?', head_block)
    target_name = name_m.group(1).strip() if name_m else None
    target_path = path_m.group(1).strip() if path_m else None
    return target_name, target_path


def _extract_generic_path(head_block: str) -> tuple[str | None, str | None]:
    """Extract Path: and optional Name: from docstrings, HTML comments, or line comments."""
    target_path: str | None = None
    target_name: str | None = None

    docstring_m = re.search(
        r'^(?:"""|\'\'\')[ \t]*Path:[ \t]*["\']?([^\r\n"\']+)["\']?',
        head_block,
        re.MULTILINE | re.IGNORECASE,
    )
    if docstring_m:
        target_path = docstring_m.group(1).strip()
    else:
        generic_m = re.search(
            r"^[ \t]*(?:#|<!--|//|/\*|\*)+[ \t]*Path:[ \t]*[\"'`]?([^\r\n>\"\*]+)[\"'`]?",
            head_block,
            re.MULTILINE | re.IGNORECASE,
        )
        if generic_m:
            target_path = generic_m.group(1).strip()

    name_m = re.search(
        r"^[ \t]*(?:#|<!--|//|/\*|\*)+[ \t]*Name:[ \t]*[\"'`]?([^\r\n>\*/\"'`]+)[\"'`]?",
        head_block,
        re.MULTILINE | re.IGNORECASE,
    )
    if name_m:
        target_name = name_m.group(1).strip()

    return target_name, target_path


def _extract_raw_header_pair(
    content: str,
    head_block: str,
    suffix: str,
) -> tuple[str | None, str | None]:
    """Dispatch raw (target_name, target_path_str) extraction by file format."""
    if suffix == ".ipynb":
        try:
            return _extract_ipynb_path(content)
        except (json.JSONDecodeError, AttributeError, TypeError, ValueError):
            return None, None
    # Prioritize Line-1 # Path: hash-comment headers on YAML/TOML over body keys.
    if suffix in (".toml", ".yaml", ".yml"):
        gen_name, gen_path = _extract_generic_path(head_block)
        if gen_path:
            return gen_name, gen_path
        return _extract_structured_path(head_block)
    if suffix in (".json", ".txt"):
        return _extract_structured_path(head_block)
    if suffix == ".md":
        if _YAML_FRONTMATTER_RE.match(content):
            return _extract_structured_path(head_block)
    return None, None


def _resolve_contained_destination(
    raw_name: str | None,
    raw_path: str,
    root_dir: Path,
) -> tuple[str, Path] | None:
    """Normalize header tokens and resolve destination path inside root_dir."""
    cleaned_path = _clean_token(raw_path)
    cleaned_name = _clean_token(raw_name) if raw_name else Path(cleaned_path).name

    raw_dest = root_dir / Path(cleaned_path)
    candidate_dest = (
        raw_dest / cleaned_name
        if (raw_dest.is_dir() or cleaned_path.endswith(("/", "\\")))
        else raw_dest
    )

    try:
        resolved_dest = ensure_within_root(candidate_dest, root_dir)
    except ValueError:
        return None

    return cleaned_name, resolved_dest


def parse_metadata_header(file_path: Path, root_dir: Path) -> tuple[str | None, Path | None]:
    """Extract destination filename and resolved workspace path from the first 3 lines.

    Returns (None, None) if the file cannot be read, lacks a routing header
    within the first 3 lines, or resolves outside root_dir.
    """
    try:
        content = file_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None, None

    suffix = file_path.suffix.lower()
    head_block = "\n".join(content.splitlines()[:HEADER_SCAN_LINES])
    target_name, target_path_str = _extract_raw_header_pair(content, head_block, suffix)

    # --- Generic Docstring / Comment Fallback ---
    if not target_path_str:
        gen_name, gen_path = _extract_generic_path(head_block)
        target_path_str = gen_path
        if not target_name:
            target_name = gen_name

    if not target_path_str:
        return None, None

    resolved = _resolve_contained_destination(target_name, target_path_str, root_dir)
    return resolved if resolved is not None else (None, None)
