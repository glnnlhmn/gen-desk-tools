"""Path: src/gen_desk_tools/menu/__init__.py

Public package facade for the GenDesk Tools layered interactive menu (gd-menu).

Re-exports the session model, valid scope tuple, argument parser builder,
interactive loop runner, and CLI entrypoint so external callers and
``pyproject.toml`` console scripts consume ``gen_desk_tools.menu`` directly.
"""

from __future__ import annotations

from gen_desk_tools.menu.cli import build_parser, main, run_menu
from gen_desk_tools.menu.session import VALID_MODES, MenuSession

__version__ = "1.1.0+build.1"

__all__ = [
    "VALID_MODES",
    "MenuSession",
    "build_parser",
    "main",
    "run_menu",
]
