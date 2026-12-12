"""Path: tests/test_gen_desk_tools/test_readme_gen/test_generator.py

Unit, regression, and integration tests for gen_desk_tools.readme_gen.generator.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from gen_desk_tools.core import config as core_config
from gen_desk_tools.readme_gen.generator import (
    DEFAULT_PACKAGES_REL_PATH,
    _resolve_manifest_path,
    _synthesize_package_entry,
    compute_content_hash,
    discover_packages,
    generate_package_readme,
    is_unmodified_generated_readme,
    load_package_definitions,
    prompt_overwrite,
    resolve_target_packages,
    run,
    sync_manifest_file,
)

__version__ = "1.1.0+build.2"


def _write_manifest(manifest_path: Path, packages_toml: str) -> None:
    """Write a UTF-8 TOML package manifest fixture."""
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(packages_toml, encoding="utf-8")


# ==========================================================================
# GROUP 1: Smoke & Primary Entrypoints
# Note: End-to-end run() generating a hashed README.md from a TOML manifest.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.integration
def test_run_generates_hashed_readme_from_manifest(gdt_workspace: Path) -> None:
    """Verify run() reads the manifest, renders Markdown with hash, and writes README.md."""
    pkg_dir = gdt_workspace / "src" / "gda" / "demo"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "mod.py").write_text(
        '"""Path: src/gda/demo/mod.py\n\nDemo module."""\n__version__ = "1.0.0+build.1"\n',
        encoding="utf-8",
    )
    manifest = gdt_workspace / "packages.toml"
    _write_manifest(
        manifest,
        'default_root = "."\n\n'
        "[[packages]]\n"
        'path = "src/gda/demo"\n'
        'title = "Demo Package"\n'
        'role = "Demo role."\n'
        'test_path = "tests/test_gda/test_demo"\n'
        'quality_gate = "100.0%"\n',
    )

    exit_code = run(root_dir=gdt_workspace, packages_config=manifest, verbose=True)

    readme = pkg_dir / "README.md"
    assert exit_code == 0
    assert readme.is_file()
    content = readme.read_text(encoding="utf-8")
    assert "# Demo Package" in content
    assert "<!-- Generated dynamically by `gd-readme` -->" in content
    assert "\n<!-- gd-readme-hash: " in content
    assert is_unmodified_generated_readme(content) is True


# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: Hashing, scope alias/prefix filtering, and Markdown rendering.
# ==========================================================================


@pytest.mark.unit
@pytest.mark.parametrize(
    "tag_name",
    ["gd-readme-hash", "gdrm-hash"],
    ids=["current_gd_readme_hash", "legacy_gdrm_hash"],
)
def test_is_unmodified_generated_readme_validates_embedded_hash(tag_name: str) -> None:
    """Verify valid LF/CRLF gd-readme-hash and legacy gdrm-hash tags validate while edits fail."""
    body = "# Title\n\n---\n<!-- Generated dynamically by `gd-readme` -->"
    digest = compute_content_hash(body)
    valid_lf = f"{body}\n<!-- {tag_name}: {digest} -->\n"
    valid_crlf = valid_lf.replace("\n", "\r\n")
    tampered = f"{body} edited\n<!-- {tag_name}: {digest} -->\n"

    assert is_unmodified_generated_readme(valid_lf) is True
    assert is_unmodified_generated_readme(valid_crlf) is True
    assert is_unmodified_generated_readme(tampered) is False
    assert is_unmodified_generated_readme("# Manual README without hash\n") is False


@pytest.mark.unit
def test_resolve_target_packages_filters_by_alias_and_prefix(tmp_path: Path) -> None:
    """Verify subsystem aliases ('gda') and prefixes ('src') match all nested manifest entries."""
    manifest = [
        {"path": "src/gda/core"},
        {"path": "src/gda/model/atom"},
        {"path": "src/cli/main"},
    ]

    assert resolve_target_packages(manifest, tmp_path, target=None) == manifest
    assert resolve_target_packages(manifest, tmp_path, target="gda") == [
        {"path": "src/gda/core"},
        {"path": "src/gda/model/atom"},
    ]
    assert resolve_target_packages(manifest, tmp_path, target="src/cli/main") == [
        {"path": "src/cli/main"},
    ]


@pytest.mark.unit
def test_generate_package_readme_renders_subpackages_and_exports(tmp_path: Path) -> None:
    """Verify subpackage links, fallback descriptions, and __init__.__all__ exports render."""
    pkg = tmp_path / "src" / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text('__all__ = ["PublicAPI"]\n', encoding="utf-8")
    (pkg / "alpha.py").write_text(
        '"""Alpha summary."""\n__version__ = "1.0.0+build.1"\n', encoding="utf-8"
    )

    sub_a = pkg / "sub_a"
    sub_a.mkdir()
    (sub_a / "__init__.py").write_text('"""Sub A summary."""\n', encoding="utf-8")
    (sub_a / "README.md").write_text("# Sub A\n", encoding="utf-8")

    sub_b = pkg / "sub_b"
    sub_b.mkdir()
    (sub_b / "__init__.py").write_text("x = 1\n", encoding="utf-8")

    (pkg / "sub_c").mkdir()
    (pkg / "_ignored").mkdir()

    pkg_info = {
        "path": "src/pkg",
        "title": "Pkg Title",
        "role": "Pkg Role",
        "test_path": "tests/test_pkg",
        "quality_gate": "100.0%",
    }
    rendered = generate_package_readme(pkg_info, tmp_path)

    assert "- **[sub_a/](sub_a/README.md)**: Sub A summary." in rendered
    assert "- **`sub_b/`**: Subpackage domain entities and enumerations." in rendered
    assert "- **`sub_c/`**: Subpackage domain entities and enumerations." in rendered
    assert "_ignored" not in rendered
    assert "Exports: `PublicAPI`." in rendered
    assert rendered.endswith(
        "---\n<!-- Generated dynamically by `gd-readme` -->\n"
        f"<!-- gd-readme-hash: {compute_content_hash(rendered.rsplit(chr(10), 2)[0])} -->\n"
    )


@pytest.mark.unit
def test_generate_package_readme_handles_init_without_all_and_missing_init(
    tmp_path: Path,
) -> None:
    """Verify export footer adapts when __init__.py lacks __all__ or does not exist."""
    pkg_a = tmp_path / "pkg_a"
    pkg_a.mkdir()
    (pkg_a / "__init__.py").write_text("x = 1\n", encoding="utf-8")
    pkg_b = tmp_path / "pkg_b"
    pkg_b.mkdir()

    base_info: dict[str, Any] = {
        "title": "T",
        "role": "R",
        "test_path": "tests/t",
        "quality_gate": "100%",
    }
    rendered_a = generate_package_readme({**base_info, "path": "pkg_a"}, tmp_path)
    rendered_b = generate_package_readme({**base_info, "path": "pkg_b"}, tmp_path)

    assert "explicitly declared in `__all__`" in rendered_a
    assert "Direct submodule imports supported." in rendered_b


# ==========================================================================
# GROUP 3: Edge Cases & Boundary Conditions
# Note: Unlisted directory synthesis, manifest edge cases, and prompt choices.
# ==========================================================================


@pytest.mark.regression
def test_resolve_target_packages_synthesizes_unlisted_relative_and_absolute_dirs(
    tmp_path: Path,
) -> None:
    """Verify unlisted existing directories produce synthesized package metadata."""
    unlisted = tmp_path / "src" / "custom"
    unlisted.mkdir(parents=True)

    rel_result = resolve_target_packages([], tmp_path, target="src/custom")
    abs_result = resolve_target_packages([], tmp_path, target=str(unlisted))

    assert rel_result[0]["path"] == "src/custom"
    assert abs_result[0]["path"] == str(unlisted).replace("\\", "/")


@pytest.mark.regression
def test_load_package_definitions_without_default_root_returns_none(tmp_path: Path) -> None:
    """Verify manifests omitting default_root return None for the root element."""
    manifest = tmp_path / "packages.toml"
    _write_manifest(manifest, '[[packages]]\npath = "src/a"\n')

    default_root, packages = load_package_definitions(manifest)

    assert default_root is None
    assert packages == [{"path": "src/a"}]


@pytest.mark.regression
@pytest.mark.parametrize(
    ("raw_input", "expected"),
    [("y", "y"), ("yes", "y"), ("n", "n"), ("no", "n"), ("a", "a"), ("all", "a"), ("q", "q")],
    ids=["y", "yes", "n", "no", "a", "all", "q"],
)
def test_prompt_overwrite_accepts_all_valid_choices(
    raw_input: str,
    expected: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify prompt_overwrite normalizes y/n/a/q responses."""
    monkeypatch.setattr("builtins.input", lambda _prompt: raw_input)
    assert prompt_overwrite(Path("README.md")) == expected


@pytest.mark.regression
def test_prompt_overwrite_reprompts_on_invalid_and_handles_eof(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify invalid input reprompts and EOFError returns 'q'."""
    responses = iter(["invalid", "quit"])
    monkeypatch.setattr("builtins.input", lambda _prompt: next(responses))
    assert prompt_overwrite(Path("README.md")) == "q"

    def _raise_eof(_prompt: str) -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", _raise_eof)
    assert prompt_overwrite(Path("README.md")) == "q"


@pytest.mark.regression
def test_sync_manifest_file_escapes_special_toml_characters_round_trip(tmp_path: Path) -> None:
    """Verify GAP-11/GAP-12: quotes, backslashes, and newlines round-trip cleanly in TOML."""
    manifest_out = tmp_path / "config" / "readme_gen.toml"
    packages = [
        {
            "path": "src/demo/quoted",
            "title": 'Demo "Quoted" \\ Package',
            "role": "Line 1\nLine 2",
            "test_path": "tests/test_demo/test_quoted",
            "quality_gate": ">= 95.0%",
        }
    ]
    sync_manifest_file(manifest_out, packages)
    _, loaded = load_package_definitions(manifest_out)

    assert loaded[0]["title"] == 'Demo "Quoted" \\ Package'
    assert loaded[0]["role"] == "Line 1\nLine 2"


# ==========================================================================
# GROUP 4: Error Handling & Validation Failures
# Note: Missing manifests, unknown targets, and bad GDT config paths.
# ==========================================================================


@pytest.mark.regression
def test_load_package_definitions_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    """Verify load_package_definitions raises FileNotFoundError for a missing manifest."""
    with pytest.raises(FileNotFoundError, match="Package manifest not found"):
        load_package_definitions(tmp_path / "missing.toml")


@pytest.mark.regression
def test_resolve_target_packages_unknown_target_raises_file_not_found(tmp_path: Path) -> None:
    """Verify unknown targets absent from both manifest and disk raise FileNotFoundError."""
    with pytest.raises(FileNotFoundError, match="not found in configuration or filesystem"):
        resolve_target_packages([], tmp_path, target="src/nonexistent")


@pytest.mark.regression
def test_run_returns_one_on_config_or_manifest_failure(gdt_workspace: Path) -> None:
    """Verify run() returns exit code 1 when GDT config or package manifest loading fails."""
    code_bad_cfg = run(
        root_dir=gdt_workspace,
        config_path=gdt_workspace / "missing_gdt.toml",
    )
    assert code_bad_cfg == 1

    code_bad_manifest = run(
        root_dir=gdt_workspace,
        packages_config=gdt_workspace / "missing_packages.toml",
    )
    assert code_bad_manifest == 1


# ==========================================================================
# GROUP 5: Filesystem, CLI & Integration
# Note: Unchanged skip, hash auto-update, hand-edit prompting, and root protection.
# ==========================================================================


@pytest.mark.integration
def test_run_skips_unchanged_and_auto_updates_unmodified_generated_readme(
    gdt_workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify identical READMEs skip and unmodified generated READMEs auto-update on code change."""
    pkg_dir = gdt_workspace / "src" / "gda" / "auto"
    pkg_dir.mkdir(parents=True)
    mod = pkg_dir / "item.py"
    mod.write_text('"""V1 summary."""\n__version__ = "1.0.0+build.1"\n', encoding="utf-8")

    manifest = gdt_workspace / "packages.toml"
    _write_manifest(
        manifest,
        "[[packages]]\n"
        'path = "src/gda/auto"\n'
        'title = "Auto"\n'
        'role = "Role"\n'
        'test_path = "tests/auto"\n'
        'quality_gate = "100%"\n'
        "[[packages]]\n"
        'path = "src/gda/missing_dir"\n'
        'title = "Missing"\n'
        'role = "Role"\n'
        'test_path = "tests/missing"\n'
        'quality_gate = "100%"\n',
    )
    monkeypatch.setattr(core_config, "find_registry_file", lambda start_dir=None: None)
    monkeypatch.chdir(gdt_workspace)

    assert run(packages_config=manifest) == 0
    assert run(packages_config=manifest) == 0
    mod.write_text('"""V2 summary."""\n__version__ = "1.0.0+build.2"\n', encoding="utf-8")
    assert run(packages_config=manifest) == 0

    assert "1.0.0+build.2" in (pkg_dir / "README.md").read_text(encoding="utf-8")


@pytest.mark.integration
def test_run_auto_updates_legacy_gdrm_hash_readme_to_gd_readme_hash(
    gdt_workspace: Path,
) -> None:
    """Verify unmodified READMEs carrying legacy gdrm-hash auto-migrate without prompting."""
    pkg_dir = gdt_workspace / "src" / "gda" / "legacy"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "mod.py").write_text(
        '"""Legacy mod."""\n__version__ = "1.0.0+build.1"\n', encoding="utf-8"
    )

    legacy_body = "# Legacy README\n\n---\nGenerated dynamically by `gen_desk_tools.readme_gen` (`gd-readme`)."
    legacy_digest = compute_content_hash(legacy_body)
    readme = pkg_dir / "README.md"
    readme.write_text(f"{legacy_body}\n<!-- gdrm-hash: {legacy_digest} -->\n", encoding="utf-8")

    manifest = gdt_workspace / "packages.toml"
    _write_manifest(
        manifest,
        '[[packages]]\npath = "src/gda/legacy"\ntitle = "Migrated"\nrole = "R"\n'
        'test_path = "tests/legacy"\nquality_gate = "100%"\n',
    )

    assert run(root_dir=gdt_workspace, packages_config=manifest, no_prompts=True) == 0
    updated = readme.read_text(encoding="utf-8")
    assert "# Migrated" in updated
    assert "<!-- gd-readme-hash: " in updated


@pytest.mark.integration
def test_run_hand_edited_readme_prompt_decisions_yes_skip_all_and_quit(
    gdt_workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify hand-edited subpackage READMEs prompt and honor 'y', 'n', 'a', and 'q'."""
    pkg_1 = gdt_workspace / "src" / "gda" / "p1"
    pkg_2 = gdt_workspace / "src" / "gda" / "p2"
    pkg_1.mkdir(parents=True)
    pkg_2.mkdir(parents=True)
    (pkg_1 / "README.md").write_text("# Hand-edited 1\n", encoding="utf-8")
    (pkg_2 / "README.md").write_text("# Hand-edited 2\n", encoding="utf-8")

    manifest = gdt_workspace / "packages.toml"
    _write_manifest(
        manifest,
        '[[packages]]\npath = "src/gda/p1"\ntitle = "P1"\nrole = "R"\n'
        'test_path = "t"\nquality_gate = "100%"\n'
        '[[packages]]\npath = "src/gda/p2"\ntitle = "P2"\nrole = "R"\n'
        'test_path = "t"\nquality_gate = "100%"\n',
    )

    # Decline first ('n'), then abort on second ('q')
    choices = iter(["n", "q"])
    monkeypatch.setattr("builtins.input", lambda _p: next(choices))
    assert run(root_dir=gdt_workspace, packages_config=manifest) == 0
    assert (pkg_1 / "README.md").read_text(encoding="utf-8") == "# Hand-edited 1\n"
    assert (pkg_2 / "README.md").read_text(encoding="utf-8") == "# Hand-edited 2\n"

    # Accept first ('y') only, then decline second ('n')
    choices_yn = iter(["y", "n"])
    monkeypatch.setattr("builtins.input", lambda _p: next(choices_yn))
    assert run(root_dir=gdt_workspace, packages_config=manifest) == 0
    assert "# P1" in (pkg_1 / "README.md").read_text(encoding="utf-8")
    assert (pkg_2 / "README.md").read_text(encoding="utf-8") == "# Hand-edited 2\n"

    # Restore hand-edit on p1 and choose 'a' (all) -> overwrites both without re-prompting
    (pkg_1 / "README.md").write_text("# Hand-edited 1 again\n", encoding="utf-8")
    monkeypatch.setattr("builtins.input", lambda _p: "a")
    assert run(root_dir=gdt_workspace, packages_config=manifest) == 0
    assert "# P1" in (pkg_1 / "README.md").read_text(encoding="utf-8")
    assert "# P2" in (pkg_2 / "README.md").read_text(encoding="utf-8")


@pytest.mark.unit
def test_discover_packages_synthesizes_and_merges_overrides(tmp_path: Path) -> None:
    """Verify discover_packages skips roots/excluded dirs and merges manifest overrides."""
    # No src/ directory returns only non-root manifest overrides
    assert discover_packages(
        tmp_path,
        manifest_packages=[
            {"path": "src/demo"},
            {"path": "src/demo/only_in_manifest"},
        ],
    ) == [{"path": "src/demo/only_in_manifest"}]

    pkg_root = tmp_path / "src" / "demo"
    pkg_root.mkdir(parents=True)
    (pkg_root / "__init__.py").write_text('"""Top-level root."""\n', encoding="utf-8")

    pkg_a = pkg_root / "alpha"
    pkg_a.mkdir(parents=True)
    (pkg_a / "__init__.py").write_text('"""Alpha docstring."""\n', encoding="utf-8")

    pkg_b = pkg_root / "beta"
    pkg_b.mkdir(parents=True)
    (pkg_b / "__init__.py").write_text("x = 1\n", encoding="utf-8")

    excluded = tmp_path / "src" / ".hidden"
    excluded.mkdir(parents=True)
    (excluded / "__init__.py").write_text('"""Ignored."""\n', encoding="utf-8")

    other = tmp_path / "custom_pkg"
    other.mkdir()
    assert _synthesize_package_entry(other, tmp_path)["test_path"] == "tests/test_custom_pkg"

    packages = discover_packages(
        tmp_path,
        manifest_packages=[
            {"path": "src/demo", "title": "Protected Root"},
            {"path": r"src\demo\alpha\\", "title": "Custom Alpha"},
            {"path": "src/demo/extra_manifest_only", "title": "Extra"},
            {"title": "Missing Path Ignored"},
        ],
    )
    by_path = {p["path"]: p for p in packages}
    assert "src/demo" not in by_path
    assert by_path["src/demo/alpha"]["title"] == "Custom Alpha"
    assert by_path["src/demo/alpha"]["role"] == "Alpha docstring."
    assert by_path["src/demo/beta"]["role"] == "Architectural subsystem package."
    assert "src/.hidden" not in by_path
    assert "src/demo/extra_manifest_only" in by_path

    manifest_out = tmp_path / "config" / "readme_gen.toml"
    sync_manifest_file(manifest_out, packages)
    _, loaded = load_package_definitions(manifest_out)
    assert len(loaded) == len(packages)


@pytest.mark.integration
def test_run_resolves_project_manifest_sync_and_force_overwrite(
    gdt_workspace: Path,
) -> None:
    """Verify _resolve_manifest_path defaults to config/readme_gen.toml, syncs, and force-writes."""
    pkg = gdt_workspace / "src" / "gda" / "demo"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text('"""Demo package."""\n', encoding="utf-8")
    readme = pkg / "README.md"
    readme.write_text("# Hand-edited\n", encoding="utf-8")

    assert _resolve_manifest_path(gdt_workspace, {}, None) == (
        gdt_workspace / DEFAULT_PACKAGES_REL_PATH
    )
    assert DEFAULT_PACKAGES_REL_PATH == Path("config/readme_gen.toml")

    cfg_rel = {"readme_gen": {"manifest": "config/custom_readme.toml"}}
    assert _resolve_manifest_path(gdt_workspace, cfg_rel, None) == (
        gdt_workspace / "config" / "custom_readme.toml"
    )

    abs_manifest = (gdt_workspace / "abs_readme.toml").resolve()
    cfg_abs = {"readme_gen": {"manifest": str(abs_manifest)}}
    assert _resolve_manifest_path(gdt_workspace, cfg_abs, None) == abs_manifest

    assert run(root_dir=gdt_workspace, force=True, sync_manifest=True) == 0

    config_manifest = gdt_workspace / "config" / "readme_gen.toml"
    assert config_manifest.is_file()
    assert "# Package Documentation (src/gda/demo)" in readme.read_text(encoding="utf-8")

    config_manifest.unlink()
    assert run(root_dir=gdt_workspace, force=True) == 0


@pytest.mark.regression
@pytest.mark.integration
def test_run_protects_package_root_readme_even_under_force_and_sync_manifest(
    gdt_workspace: Path,
) -> None:
    """Verify #53: top-level package root README.md is never overwritten or synced."""
    pkg_root = gdt_workspace / "src" / "gen_desk_tools"
    pkg_sub = pkg_root / "menu"
    pkg_sub.mkdir(parents=True)
    (pkg_root / "__init__.py").write_text('"""Root package."""\n', encoding="utf-8")
    (pkg_sub / "__init__.py").write_text('"""Menu subpackage."""\n', encoding="utf-8")

    root_readme = pkg_root / "README.md"
    root_readme.write_text("# Hand-authored Root Overview\n", encoding="utf-8")

    # Even with force=True, sync_manifest=True, or targeting src/gen_desk_tools directly:
    assert run(root_dir=gdt_workspace, force=True, sync_manifest=True) == 0
    assert root_readme.read_text(encoding="utf-8") == "# Hand-authored Root Overview\n"
    assert (pkg_sub / "README.md").is_file()

    _, synced = load_package_definitions(gdt_workspace / "config" / "readme_gen.toml")
    assert all(entry["path"] != "src/gen_desk_tools" for entry in synced)

    # Direct target against a package root with no subpackages still skips writing.
    isolated_root = gdt_workspace / "src" / "standalone"
    isolated_root.mkdir(parents=True)
    isolated_readme = isolated_root / "README.md"
    isolated_readme.write_text("# Keep Me\n", encoding="utf-8")
    assert run(target="src/standalone", root_dir=gdt_workspace, force=True) == 0
    assert isolated_readme.read_text(encoding="utf-8") == "# Keep Me\n"
