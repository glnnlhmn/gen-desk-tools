"""Path: tests/test_gen_desk_tools/test_menu_session.py

Unit, regression, and smoke tests for gen_desk_tools.menu session state,
CLI parsing, __main__ delegation, _safe_input, and _dispatch_cli.
"""

from __future__ import annotations

import importlib
import logging
import runpy
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from gen_desk_tools.menu import (
    MenuSession,
    build_parser,
    main,
    run_menu,
)
from gen_desk_tools.menu.handlers import _dispatch_cli, _safe_input
from gen_desk_tools.menu.session import _init_session

__version__ = "1.1.0+build.1"


def _make_system_exit(code: Any) -> Callable[[list[str] | None], None]:
    """Return a fake CLI callable that raises SystemExit(code)."""

    def _runner(_: list[str] | None) -> None:
        raise SystemExit(code)

    return _runner


def _raise_runtime_error(_: list[str] | None) -> None:
    """Simulate an unexpected runtime failure inside a dispatched tool."""
    raise RuntimeError("boom")


# ==========================================================================
# GROUP 1: Smoke & Primary Entrypoints
# Note: Menu startup, clean exit, and python -m gen_desk_tools(.menu) execution.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.integration
def test_run_menu_starts_and_exits_cleanly_on_zero(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify run_menu prints the main menu banner and exits with code 0 on '0'."""
    monkeypatch.setattr("builtins.input", lambda _: "0")
    args = build_parser().parse_args(["--root", str(tmp_path), "--debug"])

    assert run_menu(args) == 0
    out = capsys.readouterr().out
    assert "=== GenDesk Tools" in out
    assert "Debug: ON" in out
    assert "Exiting GenDesk Tools." in out


@pytest.mark.integration
def test_run_menu_quiet_suppresses_banners_and_exit_notice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify run_menu suppresses menu banners and exit message when --quiet is active."""
    monkeypatch.setattr("builtins.input", lambda _: "0")
    args = build_parser().parse_args(["--root", str(tmp_path), "--quiet"])

    assert run_menu(args) == 0
    assert capsys.readouterr().out == ""


@pytest.mark.integration
def test_main_and_module_entrypoint_delegate_to_run_menu(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify main(), python -m gen_desk_tools, and python -m gen_desk_tools.menu exit 0."""
    monkeypatch.setattr("builtins.input", lambda _: "0")
    with pytest.raises(SystemExit) as exc_info:
        main(["--root", str(tmp_path)])
    assert exc_info.value.code == 0

    for mod_name in ("gen_desk_tools.__main__", "gen_desk_tools.menu.__main__"):
        with (
            patch("sys.argv", ["gd-menu", "--root", str(tmp_path)]),
            pytest.raises(SystemExit) as mod_exc,
        ):
            runpy.run_module(mod_name, run_name="__main__")
        assert mod_exc.value.code == 0

        mod = importlib.import_module(mod_name)
        assert mod.__name__ == mod_name


# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: Parser --scope/--include-tests flags, default project, and session argv.
# ==========================================================================


@pytest.mark.unit
def test_build_parser_accepts_scope_and_include_tests() -> None:
    """Verify build_parser accepts --scope and --include-tests alongside --project."""
    args = build_parser().parse_args(
        ["--project", "gen-desk-tools", "--scope", "gda", "--include-tests"]
    )
    assert args.project == "gen-desk-tools"
    assert args.scope == "gda"
    assert args.include_tests is True


@pytest.mark.unit
def test_menu_session_common_argv_propagates_and_omits_optional_flags(tmp_path: Path) -> None:
    """Verify MenuSession.common_argv propagates root/config and mutually exclusive verbosity."""
    cfg_file = tmp_path / "gdt.toml"
    debug_session = MenuSession(
        root=tmp_path,
        config_path=cfg_file,
        verbose=True,
        debug=True,
    )
    debug_argv = debug_session.common_argv()
    assert "--root" in debug_argv and str(tmp_path) in debug_argv
    assert "--config" in debug_argv and str(cfg_file) in debug_argv
    assert "--debug" in debug_argv
    assert "--verbose" not in debug_argv

    verbose_session = MenuSession(root=tmp_path, verbose=True)
    assert "--verbose" in verbose_session.common_argv()

    quiet_session = MenuSession(root=tmp_path, quiet=True, verbose=True)
    quiet_argv = quiet_session.common_argv()
    assert "--quiet" in quiet_argv
    assert "--verbose" not in quiet_argv

    minimal_session = MenuSession(root=tmp_path)
    assert minimal_session.common_argv() == ["--root", str(tmp_path)]


@pytest.mark.unit
def test_menu_session_common_argv_uses_project_instead_of_root_when_set(tmp_path: Path) -> None:
    """Verify MenuSession.common_argv emits --project without --root when project is active."""
    session = MenuSession(root=tmp_path, project="gen-desk-tools")
    assert session.common_argv() == ["--project", "gen-desk-tools"]
    assert session.status_banner().startswith("Project: gen-desk-tools | Mode: gd_tools")


@pytest.mark.unit
def test_init_session_uses_default_project_when_only_root_provided(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify _init_session uses the default project when only --root is supplied."""
    monkeypatch.setattr("gen_desk_tools.menu.session.resolve_project_root", lambda **_kw: tmp_path)
    monkeypatch.setattr(
        "gen_desk_tools.menu.session.load_gdt_config",
        lambda **_kw: {"default_mode": "gd_tools"},
    )
    args = build_parser().parse_args(["--root", str(tmp_path)])

    result = _init_session(args)

    assert result is not None
    session, _cfg, _logger = result
    assert session.project == "gen-desk"
    assert session.root == tmp_path
    assert session.explicit_root is True
    assert session.common_argv()[:2] == ["--root", str(tmp_path)]


@pytest.mark.unit
def test_init_session_accepts_matching_root_and_project(tmp_path: Path) -> None:
    """Verify _init_session succeeds when --root matches the registered --project root."""
    expected_root = tmp_path / "expected_root"
    expected_root.mkdir()
    registry = tmp_path / "gen_desk_tools.toml"
    registry.write_text(
        'default_project = "gen-desk"\n\n'
        "[projects.gen-desk]\n"
        f'root = "{expected_root.as_posix()}"\n',
        encoding="utf-8",
    )
    args = build_parser().parse_args(
        ["--root", str(expected_root), "--project", "gen-desk", "--config", str(registry)]
    )

    result = _init_session(args)

    assert result is not None
    session, _cfg, _logger = result
    assert session.project == "gen-desk"
    assert session.root.resolve() == expected_root.resolve()


# ==========================================================================
# GROUP 4: Error Handling & Validation Failures
# Note: _safe_input interrupts, _dispatch_cli normalization, and bad combos.
# ==========================================================================


@pytest.mark.regression
@pytest.mark.parametrize(
    "exc_cls",
    [EOFError, KeyboardInterrupt],
    ids=["eof_error", "keyboard_interrupt"],
)
def test_safe_input_returns_none_on_interrupt_exceptions(
    monkeypatch: pytest.MonkeyPatch,
    exc_cls: type[BaseException],
) -> None:
    """Verify _safe_input catches EOFError and KeyboardInterrupt without crashing."""

    def _raise_exc(_: str) -> str:
        raise exc_cls()

    monkeypatch.setattr("builtins.input", _raise_exc)
    assert _safe_input("Prompt: ") is None


@pytest.mark.regression
@pytest.mark.parametrize(
    ("main_fn", "expected_code", "expected_err"),
    [
        (lambda _: None, 0, None),
        (lambda _: 0, 0, None),
        (lambda _: 2, 2, "[ERROR] tool exited with status 2."),
        # Regression (RM-04 / GAP-01): bool is an int subclass; must normalize to 0.
        (lambda _: True, 0, None),
        (lambda _: False, 0, None),
        (_make_system_exit(None), 0, None),
        (_make_system_exit(0), 0, None),
        (_make_system_exit(3), 3, "[ERROR] tool exited with status 3."),
        (_make_system_exit("err"), 1, "[ERROR] tool exited with status 1."),
        (_make_system_exit(True), 1, "[ERROR] tool exited with status 1."),
        (_raise_runtime_error, 1, "[ERROR] tool failed: boom"),
    ],
    ids=[
        "return_none",
        "return_zero",
        "return_nonzero_int",
        "return_bool_true",
        "return_bool_false",
        "system_exit_none",
        "system_exit_zero",
        "system_exit_nonzero",
        "system_exit_str",
        "system_exit_bool_true",
        "unhandled_runtime_error",
    ],
)
def test_dispatch_cli_normalizes_exit_codes_booleans_and_exceptions(
    capsys: pytest.CaptureFixture[str],
    main_fn: Callable[[list[str] | None], Any],
    expected_code: int,
    expected_err: str | None,
) -> None:
    """Verify _dispatch_cli normalizes ints, bools, SystemExit codes, and exceptions."""
    logger = logging.getLogger("test_dispatch_cli")

    assert _dispatch_cli("tool", main_fn, [], logger) == expected_code

    out = capsys.readouterr().out
    if expected_err is None:
        assert out == ""
    else:
        assert expected_err in out


@pytest.mark.regression
def test_run_menu_returns_one_on_invalid_workspace_root(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify run_menu prints an error and returns 1 when the workspace root is missing."""
    bad_args = build_parser().parse_args(["--root", str(tmp_path / "does_not_exist")])
    assert run_menu(bad_args) == 1
    assert "[ERROR] Failed to load GDT configuration" in capsys.readouterr().err


@pytest.mark.regression
def test_init_session_rejects_conflicting_root_and_project(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify _init_session fails when --root conflicts with --project registry root."""
    expected_root = tmp_path / "expected_root"
    expected_root.mkdir()
    registry = tmp_path / "gen_desk_tools.toml"
    registry.write_text(
        'default_project = "gen-desk"\n\n'
        "[projects.gen-desk]\n"
        f'root = "{expected_root.as_posix()}"\n',
        encoding="utf-8",
    )
    wrong_root = tmp_path / "wrong_root"
    wrong_root.mkdir()
    args = build_parser().parse_args(
        ["--root", str(wrong_root), "--project", "gen-desk", "--config", str(registry)]
    )

    assert _init_session(args) is None
    assert "Conflicting --root" in capsys.readouterr().err
