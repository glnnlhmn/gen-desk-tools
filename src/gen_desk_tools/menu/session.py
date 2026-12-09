"""Path: src/gen_desk_tools/menu/session.py

Session state model, configuration loading, and logger lifecycle for gd-menu.

Operational Role:
    Isolates non-interactive session state (``MenuSession``), project/root
    resolution, TOML configuration loading, and ``gd-menu`` logger setup from
    interactive console menu handlers.

Classes:
    MenuSession: Mutable session state shared across all menu actions.

Functions:
    _on_off: Format a boolean toggle as ``ON`` or ``OFF`` for display.
    _rebuild_logger: Reconfigure the ``gd-menu`` logger from session flags.
    _validate_root_project_pair: Guard against conflicting --root and --project.
    _init_session: Resolve root, load config, and build the initial session.
    apply_project_switch: Reload root, config, and logger for a new project.
"""

from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from gen_desk_tools.core.config import (
    DEFAULT_PROJECT_NAME,
    load_gdt_config,
    resolve_project_root,
)
from gen_desk_tools.core.logging import setup_tool_logger
from gen_desk_tools.core.workspace import MODE_TARGETS

__version__ = "1.0.2+build.1"

__all__ = [
    "VALID_MODES",
    "MenuSession",
    "apply_project_switch",
]

# Valid target subsystem scopes/modes exposed in CLI choices and prompts.
VALID_MODES: tuple[str, ...] = tuple(sorted([*MODE_TARGETS, "all"]))


def _on_off(flag: bool) -> str:
    """Format a boolean toggle as 'ON' or 'OFF' for menu display."""
    return "ON" if flag else "OFF"


@dataclass
class MenuSession:
    """Mutable session state inherited by every tool invoked from the menu.

    Attributes:
        root: Resolved workspace root directory for the active session.
        project: Active kebab-case project key from gen_desk_tools.toml, or None.
        explicit_root: Whether the session was launched with an explicit --root override.
        config_path: Optional explicit TOML configuration file override.
        mode: Active target subsystem scope/mode (e.g., 'gd_tools', 'gda', 'all').
        include_tests: Whether report tools include matching test directories.
        reports_dir: Relative or absolute destination directory for reports.
        verbose: Whether verbose console output is enabled.
        debug: Whether debug-level diagnostic logging is enabled.
        quiet: Whether quiet console mode is enabled.
        force: Whether force overwrite mode is propagated to supporting tools.
    """

    root: Path
    project: str | None = None
    explicit_root: bool = False
    config_path: Path | None = None
    mode: str = "gd_tools"
    include_tests: bool = False
    reports_dir: Path = Path("reports")
    verbose: bool = False
    debug: bool = False
    quiet: bool = False
    force: bool = False

    def common_argv(self) -> list[str]:
        """Build common CLI flags propagating project/root, config, and verbosity."""
        argv: list[str] = (
            ["--project", self.project]
            if (self.project and not self.explicit_root)
            else ["--root", str(self.root)]
        )
        if self.config_path is not None:
            argv.extend(["--config", str(self.config_path)])
        if self.quiet:
            argv.append("--quiet")
        elif self.debug:
            argv.append("--debug")
        elif self.verbose:
            argv.append("--verbose")
        return argv

    def status_banner(self) -> str:
        """Return a single-line pipe-delimited summary of active session settings."""
        proj_prefix = f"Project: {self.project} | " if self.project else ""
        return (
            f"{proj_prefix}Mode: {self.mode} | Tests: {_on_off(self.include_tests)} "
            f"| Reports: {self.reports_dir} | Verbose: {_on_off(self.verbose)} "
            f"| Debug: {_on_off(self.debug)}"
        )


def _rebuild_logger(session: MenuSession, cfg: dict[str, Any]) -> logging.Logger:
    """Reconfigure the gd-menu logger using current session verbosity flags."""
    return setup_tool_logger(
        "gd-menu",
        session.root,
        cfg,
        verbose=session.verbose,
        debug=session.debug,
        quiet=session.quiet,
    )


def _validate_root_project_pair(
    root: Path,
    root_arg: Path | None,
    project_arg: str | None,
    config_path: Path | None,
) -> None:
    """Raise ValueError when --root and --project point to conflicting roots."""
    if root_arg is None or project_arg is None:
        return
    project_root = resolve_project_root(
        root_dir=None,
        project=project_arg,
        config_path=config_path,
    )
    if root.resolve() != project_root.resolve():
        raise ValueError(
            f"Conflicting --root ({root.resolve()}) and --project '{project_arg}' "
            f"(expected root {project_root.resolve()})."
        )


def _init_session(
    args: argparse.Namespace,
) -> tuple[MenuSession, dict[str, Any], logging.Logger] | None:
    """Resolve project root, load TOML config, and construct the initial session."""
    try:
        root = resolve_project_root(
            root_dir=args.root,
            project=args.project,
            config_path=args.config,
        )
        _validate_root_project_pair(root, args.root, args.project, args.config)
        cfg = load_gdt_config(root_dir=root, config_path=args.config, project=args.project)
    except Exception as exc:
        print(f"[ERROR] Failed to load GDT configuration: {exc}", file=sys.stderr)
        return None

    active_project = (
        args.project.strip()
        if isinstance(args.project, str) and args.project.strip()
        else str(cfg.get("project") or DEFAULT_PROJECT_NAME)
    )
    reports_dir = Path(str(cfg.get("workspace", {}).get("reports_dir", "reports")))
    mode = str(args.scope) if args.scope else str(cfg.get("default_mode", "gd_tools"))
    session = MenuSession(
        root=root,
        project=active_project,
        explicit_root=(args.root is not None),
        config_path=args.config,
        mode=mode,
        include_tests=bool(args.include_tests),
        reports_dir=reports_dir,
        verbose=bool(args.verbose),
        debug=bool(args.debug),
        quiet=bool(args.quiet),
    )
    logger = _rebuild_logger(session, cfg)
    return session, cfg, logger


def apply_project_switch(
    session: MenuSession,
    new_project: str,
) -> tuple[dict[str, Any], logging.Logger]:
    """Resolve a new project root, reload its config, and update session in-place.

    Args:
        session: Active MenuSession to update.
        new_project: Kebab-case project key registered in gen_desk_tools.toml.

    Returns:
        Tuple of reloaded GDT config dictionary and rebuilt gd-menu logger.
    """
    new_root = resolve_project_root(
        root_dir=None,
        project=new_project,
        config_path=session.config_path,
    )
    new_cfg = load_gdt_config(
        root_dir=new_root,
        config_path=session.config_path,
        project=new_project,
    )
    session.project = new_project
    session.root = new_root
    session.explicit_root = False
    session.mode = str(new_cfg.get("default_mode", session.mode))
    session.reports_dir = Path(str(new_cfg.get("workspace", {}).get("reports_dir", "reports")))
    new_logger = _rebuild_logger(session, new_cfg)
    return new_cfg, new_logger
