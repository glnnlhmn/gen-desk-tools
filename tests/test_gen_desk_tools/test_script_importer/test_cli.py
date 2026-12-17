"""Path: tests/test_gen_desk_tools/test_script_importer/test_cli.py

Unit and integration tests for gen_desk_tools.script_importer.cli, quiet/no-prompts, and __main__.
"""

from __future__ import annotations

import importlib
import logging
import runpy
import sys
from pathlib import Path
from typing import Any

import pytest

from gen_desk_tools.script_importer import cli
from gen_desk_tools.script_importer.intake import run_intake

__version__ = "1.1.0+build.3"


def _close_gd_import_logger() -> None:
    """Close and detach gd-import logger handlers to prevent Windows tmp_path locks."""
    logger = logging.getLogger("gd-import")
    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)


# ==========================================================================
# GROUP 1: Smoke & Primary Entrypoints
# Note: CLI parser construction and module entrypoint invocation.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.unit
def test_build_parser_parses_safety_clean_dry_run_and_common_flags() -> None:
    """Verify build_parser registers -f, --no-prompts, -c, -n, -q, --debug, --config, --root, --project."""
    parser = cli.build_parser()
    args = parser.parse_args(
        [
            "-f",
            "--no-prompts",
            "-c",
            "-n",
            "-q",
            "--config",
            "custom.toml",
            "--root",
            "/repo",
            "--project",
            "gen_desk",
        ]
    )

    assert args.force is True
    assert args.no_prompts is True
    assert args.clean is True
    assert args.dry_run is True
    assert args.quiet is True
    assert args.config == Path("custom.toml")
    assert args.root == Path("/repo")
    assert args.project == "gen_desk"


# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: CLI argument forwarding, --no-prompts, --dry-run, and -q/--quiet execution.
# ==========================================================================


@pytest.mark.unit
def test_main_forwards_none_project_when_omitted_and_passes_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify main() forwards project=None when omitted and passes dry_run/clean/safety flags."""
    captured: dict[str, Any] = {}

    def _fake_run_intake(**kwargs: Any) -> int:
        captured.update(kwargs)
        return 0

    monkeypatch.setattr(cli, "run_intake", _fake_run_intake)

    with pytest.raises(SystemExit) as exc_info:
        cli.main(["-f", "--no-prompts", "-c", "-n", "-q"])

    assert exc_info.value.code == 0
    assert captured["force"] is True
    assert captured["no_prompts"] is True
    assert captured["clean"] is True
    assert captured["dry_run"] is True
    assert captured["quiet"] is True
    assert captured["project"] is None


@pytest.mark.integration
def test_run_intake_honors_no_prompts_and_quiet_across_all_outcomes(
    gdt_workspace: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify --no-prompts skips destructive prompts and -q suppresses stdout messages."""
    dl_dir = gdt_workspace / "download"
    dl_dir.mkdir(parents=True, exist_ok=True)
    registry = gdt_workspace / "gen_desk_tools.toml"
    registry.write_text(
        f'default_project = "test-proj"\n\n'
        f'[script_importer]\ndownload_dir = "{dl_dir.as_posix()}"\n\n'
        f'[projects.test-proj]\nroot = "{gdt_workspace.as_posix()}"\n',
        encoding="utf-8",
    )
    existing_doc = gdt_workspace / "docs" / "note.md"
    existing_doc.parent.mkdir(parents=True, exist_ok=True)
    existing_doc.write_text("original\n", encoding="utf-8")

    try:
        # 1. Empty download directory with quiet=True emits zero stdout
        assert run_intake(config_path=registry, quiet=True) == 0
        assert capsys.readouterr().out == ""

        # 2. Unparseable file + existing unprotected file with no_prompts=True and quiet=True
        (dl_dir / "stray.txt").write_text("no routing header\n", encoding="utf-8")
        (dl_dir / "note.md").write_text("<!--Path: docs/note.md-->\nupdated\n", encoding="utf-8")
        assert run_intake(config_path=registry, clean=True, no_prompts=True, quiet=True) == 0
        assert capsys.readouterr().out == ""
        assert (dl_dir / "stray.txt").is_file()
        assert existing_doc.read_text(encoding="utf-8") == "original\n"

        # 3. Unparseable without --clean + valid relocation under quiet=True
        (dl_dir / "note.md").unlink()
        (dl_dir / "fresh.md").write_text("<!--Path: docs/fresh.md-->\nfresh\n", encoding="utf-8")
        assert run_intake(config_path=registry, clean=False, quiet=True) == 0
        assert capsys.readouterr().out == ""
        assert (gdt_workspace / "docs" / "fresh.md").is_file()

        # 4. Unparseable purge with clean=True, force=True, and quiet=True emits zero stdout
        assert run_intake(config_path=registry, clean=True, force=True, quiet=True) == 0
        assert capsys.readouterr().out == ""
        assert not (dl_dir / "stray.txt").exists()
    finally:
        _close_gd_import_logger()


# ==========================================================================
# GROUP 5: Filesystem, CLI & Integration
# Note: Executing python -m gen_desk_tools.script_importer entrypoint.
# ==========================================================================


@pytest.mark.integration
def test_package_main_module_invokes_cli_main(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify python -m gen_desk_tools.script_importer delegates to cli.main()."""
    called: list[bool] = []
    monkeypatch.setattr(cli, "main", lambda: called.append(True))

    importlib.import_module("gen_desk_tools.script_importer.__main__")
    assert called == []

    monkeypatch.delitem(sys.modules, "gen_desk_tools.script_importer.__main__", raising=False)
    runpy.run_module("gen_desk_tools.script_importer", run_name="__main__")
    assert called == [True]
