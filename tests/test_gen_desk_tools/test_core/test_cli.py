"""Path: tests/test_gen_desk_tools/test_core/test_cli.py

Unit and regression tests for gen_desk_tools.core.cli.
"""

from __future__ import annotations

import argparse
from importlib.metadata import PackageNotFoundError
from pathlib import Path

import pytest

from gen_desk_tools.core import cli as core_cli
from gen_desk_tools.core.cli import (
    add_common_args,
    add_safety_args,
    add_scope_args,
    prompt_int_default,
    prompt_yes_no,
)

__version__ = "1.1.0+build.1"

# ==========================================================================
# GROUP 1: Smoke & Composable Argument Registration
# Note: Universal flags, verbosity mutual exclusion, --version, opt-in groups.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.unit
def test_add_common_args_registers_universal_gdt_flags() -> None:
    """Verify add_common_args registers universal flags and omits legacy --prompts."""
    parser = add_common_args(argparse.ArgumentParser(prog="demo"))
    args = parser.parse_args(
        ["-v", "--config", "cfg.toml", "--root", "ws", "--project", "gen-desk"]
    )

    assert args.verbose is True
    assert args.quiet is False
    assert args.debug is False
    assert args.config == Path("cfg.toml")
    assert args.root == Path("ws")
    assert args.project == "gen-desk"
    assert not hasattr(args, "prompts")


@pytest.mark.unit
@pytest.mark.parametrize(
    "conflict_argv",
    [
        ["-q", "-v"],
        ["-q", "--debug"],
        ["-v", "--debug"],
    ],
)
def test_add_common_args_enforces_verbosity_mutual_exclusion(
    conflict_argv: list[str],
) -> None:
    """Verify -q/--quiet, -v/--verbose, and --debug cannot be combined."""
    parser = add_common_args(argparse.ArgumentParser(prog="demo"))
    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args(conflict_argv)
    assert exc_info.value.code == 2


@pytest.mark.unit
def test_add_common_args_version_prints_distribution_and_fallback(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify --version prints installed package version and falls back cleanly."""
    parser = add_common_args(argparse.ArgumentParser(prog="demo"))
    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args(["--version"])
    assert exc_info.value.code == 0
    assert "demo " in capsys.readouterr().out

    def _missing(_: str) -> str:
        raise PackageNotFoundError("gen-desk-tools")

    monkeypatch.setattr(core_cli, "_dist_version", _missing)
    fallback_parser = add_common_args(argparse.ArgumentParser(prog="demo"))
    with pytest.raises(SystemExit) as fallback_exc:
        fallback_parser.parse_args(["--version"])
    assert fallback_exc.value.code == 0
    assert core_cli.__version__ in capsys.readouterr().out


@pytest.mark.unit
def test_add_scope_args_registers_scope_and_optional_include_tests() -> None:
    """Verify add_scope_args supports choices, defaults, and optional --include-tests."""
    parser = add_scope_args(
        argparse.ArgumentParser(prog="demo"),
        choices=["gda", "all"],
        default="gda",
        include_tests=True,
    )
    args = parser.parse_args(["--scope", "all", "--include-tests"])
    assert args.scope == "all"
    assert args.include_tests is True

    no_tests_parser = add_scope_args(
        argparse.ArgumentParser(prog="demo"),
        include_tests=False,
    )
    no_tests_args = no_tests_parser.parse_args(["--scope", "core"])
    assert no_tests_args.scope == "core"
    assert not hasattr(no_tests_args, "include_tests")


@pytest.mark.unit
def test_add_safety_args_registers_force_and_no_prompts() -> None:
    """Verify add_safety_args registers -f/--force and --no-prompts."""
    parser = add_safety_args(argparse.ArgumentParser(prog="demo"))
    args = parser.parse_args(["-f", "--no-prompts"])
    assert args.force is True
    assert args.no_prompts is True


# ==========================================================================
# GROUP 2: Interactive Prompt Helpers (prompt_yes_no & prompt_int_default)
# Note: Happy paths, defaults, invalid tokens, and EOF/KeyboardInterrupt safety.
# ==========================================================================


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw_input", "default", "expected"),
    [
        ("y", False, True),
        ("YES", False, True),
        ("n", True, False),
        ("No", True, False),
        ("", True, True),
        ("", False, False),
        ("maybe", True, True),
        ("maybe", False, False),
    ],
)
def test_prompt_yes_no_parses_responses_and_defaults(
    monkeypatch: pytest.MonkeyPatch,
    raw_input: str,
    default: bool,
    expected: bool,
) -> None:
    """Verify prompt_yes_no returns expected booleans for yes, no, blank, and unknown text."""
    monkeypatch.setattr("builtins.input", lambda _: raw_input)
    assert prompt_yes_no("Proceed?", default=default) is expected


@pytest.mark.regression
@pytest.mark.parametrize("exc_type", [EOFError, KeyboardInterrupt])
def test_prompt_yes_no_returns_default_on_eof_or_interrupt(
    monkeypatch: pytest.MonkeyPatch,
    exc_type: type[BaseException],
) -> None:
    """Verify prompt_yes_no safely returns default on EOFError or KeyboardInterrupt."""

    def _raise(_: str) -> str:
        raise exc_type()

    monkeypatch.setattr("builtins.input", _raise)
    assert prompt_yes_no("Proceed?", default=True) is True
    assert prompt_yes_no("Proceed?", default=False) is False


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw_input", "default", "minimum", "expected"),
    [
        ("15", 20, 1, 15),
        ("0", 20, 1, 1),
        ("-5", 20, 1, 1),
        ("", 20, 1, 20),
        ("not-a-number", 20, 1, 20),
    ],
)
def test_prompt_int_default_parses_clamps_and_falls_back(
    monkeypatch: pytest.MonkeyPatch,
    raw_input: str,
    default: int,
    minimum: int,
    expected: int,
) -> None:
    """Verify prompt_int_default parses integers, enforces minimum, and handles invalid input."""
    monkeypatch.setattr("builtins.input", lambda _: raw_input)
    assert prompt_int_default("Lines", default, minimum=minimum) == expected


@pytest.mark.regression
@pytest.mark.parametrize("exc_type", [EOFError, KeyboardInterrupt])
def test_prompt_int_default_returns_default_on_eof_or_interrupt(
    monkeypatch: pytest.MonkeyPatch,
    exc_type: type[BaseException],
) -> None:
    """Verify prompt_int_default safely returns default on EOFError or KeyboardInterrupt."""

    def _raise(_: str) -> str:
        raise exc_type()

    monkeypatch.setattr("builtins.input", _raise)
    assert prompt_int_default("Lines", 20, minimum=1) == 20
