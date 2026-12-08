"""Path: tests/test_gen_desk_tools/test_script_importer/conftest.py

Shared fixtures for gen_desk_tools.script_importer tests.

Operational Role:
    Delegates write_registry to the hoisted write_gdt_registry fixture in
    tests/test_gen_desk_tools/conftest.py while inheriting automatic tool
    logger teardown from close_tool_loggers.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

__version__ = "1.0.1+build.2"


@pytest.fixture
def write_registry(write_gdt_registry: Callable[..., Path]) -> Callable[..., Path]:
    """Alias write_gdt_registry for script_importer test modules."""
    return write_gdt_registry
