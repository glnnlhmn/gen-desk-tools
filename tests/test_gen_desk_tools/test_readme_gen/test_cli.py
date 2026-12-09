"""Path: tests/test_gen_desk_tools/test_readme_gen/test_cli.py

Unit and integration tests for gen_desk_tools.readme_gen.cli and __main__.
"""

from __future__ import annotations

import importlib
import logging
import runpy
import sys
from pathlib import Path
from typing import Any

import pytest

from gen_desk_tools.readme_gen import cli
from gen_desk_tools.readme_gen.generator import run as run_readme_gen

__version__ = "1.1.0+build.1"


def _close_gd_readme_logger() -> None:
    """Close and detach gd-readme logger handlers to prevent Windows tmp_path locks."""
    logger = logging.getLogger("gd-readme")
    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)


# ==========================================================================
# GROUP 1: Smoke & Primary Entrypoints
# Note: CLI argument parsing and dispatch through main() and __main__.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.unit
def test_build_parser_parses_positional_and_common_flags() -> None:
    """Verify build_parser registers positional target, --scope, --no-prompts, and core flags."""
    parser = cli.build_parser()
    args = parser.parse_args(["gda", "-f", "--no-prompts", "--debug", "--root", "/repo"])

    assert args.target_pos == "gda"
    assert args.target_opt is None
    assert args.force is True
    assert args.no_prompts is True
    assert args.debug is True
    assert args.root == Path("/repo")

    scoped = parser.parse_args(["--project", "gen-desk-tools", "--scope", "gdt", "-q"])
    assert scoped.project == "gen-desk-tools"
    assert scoped.target_opt == "gdt"
    assert scoped.quiet is True


# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: Parametrized target/scope precedence, --sync-manifest, and __main__ shim.
# ==========================================================================


@pytest.mark.unit
@pytest.mark.parametrize(
    ("argv", "expected_target", "expected_project", "expected_force", "expected_sync"),
    [
        (["gda"], "gda", None, False, False),
        (["positional_pkg", "--scope", "gdt"], "gdt", None, False, False),
        (
            ["positional_pkg", "--scope", "cli", "--project", "gen-desk", "-f"],
            "cli",
            "gen-desk",
            True,
            False,
        ),
        (["--sync-manifest", "--project", "gen-desk-tools"], None, "gen-desk-tools", False, True),
    ],
    ids=[
        "positional_only",
        "scope_precedence",
        "scope_and_project_precedence",
        "sync_manifest_without_target",
    ],
)
def test_main_dispatches_to_run_and_exits_with_status_code(
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
    expected_target: str | None,
    expected_project: str | None,
    expected_force: bool,
    expected_sync: bool,
) -> None:
    """Verify main() resolves target/scope precedence and forwards flags to run()."""
    captured: dict[str, Any] = {}

    def _fake_run(**kwargs: Any) -> int:
        captured.update(kwargs)
        return 0

    monkeypatch.setattr(cli, "run", _fake_run)

    with pytest.raises(SystemExit) as exc_info:
        cli.main(argv)

    assert exc_info.value.code == 0
    assert captured["target"] == expected_target
    assert captured["project"] == expected_project
    assert captured["force"] is expected_force
    assert captured["sync_manifest"] is expected_sync


@pytest.mark.integration
def test_run_resolves_manifest_from_gdt_config_and_skips_prompts_when_no_prompts_set(
    gdt_workspace: Path,
) -> None:
    """Verify GDT config [readme_gen] manifest path and --no-prompts hand-edited skip."""
    pkg_dir = gdt_workspace / "src" / "gda" / "demo"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "mod.py").write_text(
        '"""Path: src/gda/demo/mod.py\n\nDemo."""\n__version__ = "1.0.0+build.1"\n',
        encoding="utf-8",
    )
    readme = pkg_dir / "README.md"
    readme.write_text("# Hand-edited README\n", encoding="utf-8")

    custom_manifest = gdt_workspace / "custom" / "rm.toml"
    custom_manifest.parent.mkdir(parents=True)
    custom_manifest.write_text(
        '[[packages]]\npath = "src/gda/demo"\ntitle = "Custom"\nrole = "Role"\n'
        'test_path = "tests/test_gda/test_demo"\nquality_gate = "100%"\n',
        encoding="utf-8",
    )
    gdt_cfg = gdt_workspace / "custom_gdt.toml"
    gdt_cfg.write_text('[readme_gen]\nmanifest = "custom/rm.toml"\n', encoding="utf-8")

    try:
        rc = run_readme_gen(
            target="gda",
            no_prompts=True,
            quiet=True,
            root_dir=gdt_workspace,
            config_path=gdt_cfg,
        )
    finally:
        _close_gd_readme_logger()

    assert rc == 0
    assert readme.read_text(encoding="utf-8") == "# Hand-edited README\n"


@pytest.mark.unit
def test_package_main_module_invokes_cli_main(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify python -m gen_desk_tools.readme_gen delegates to cli.main()."""
    called: list[bool] = []
    monkeypatch.setattr(cli, "main", lambda: called.append(True))

    # Exercise False branch (regular import), then clear sys.modules to avoid runpy RuntimeWarning
    importlib.import_module("gen_desk_tools.readme_gen.__main__")
    assert called == []

    monkeypatch.delitem(sys.modules, "gen_desk_tools.readme_gen.__main__", raising=False)
    runpy.run_module("gen_desk_tools.readme_gen", run_name="__main__")
    assert called == [True]
