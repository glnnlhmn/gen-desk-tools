<!-- Path: CHANGELOG.md -->

# Changelog

All notable changes to `gen-desk-tools` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/),
and this project adheres to Semantic Versioning for release versions.

## [Unreleased]

### Fixed
- Enforce conflicting `--root` and `--project` validation centrally in `core.config` (`resolve_project_root()` and `load_gdt_config()`) across all CLI entrypoints, removing duplicate checks from `menu.session` and `script_importer.intake` (#90).
- Decode non-UTF-8 subprocess `stdout` and `stderr` bytes safely with `errors="replace"` in `core.process.run_command()` so Windows console output never raises `UnicodeDecodeError` (#103).

## [1.1.0] - 2026-12-09

### Added
- Added root `CHANGELOG.md` to track release-over-release changes across versions, including documenting the addition of the changelog itself.
- Added composable CLI option builders in `core/cli.py`, `-q/--quiet` silent mode across tools, `--version` support, and cross-CLI contract tests.
- Added GitHub Actions CI quality gates across Linux and Windows along with repository templates and contributor/quality documentation.

### Changed
- Standardized `gd-*` entrypoints (retaining `gsi` as an alias), unified `--config` handling, standardized `--include-tests`, and unified timestamped report filenames.
- Decomposed monolithic `menu.py` into the `src/gen_desk_tools/menu/` subpackage and lifted repository documentation density.
- Protected top-level package root `README.md` files in `gd-readme` and reported purged counts in `gd-import` / `gsi -c`.
- Consolidated shared test fixtures and logger teardown in `tests/test_gen_desk_tools/conftest.py`.

### Removed
- Removed unused `--prompts`, CLI output-directory flags, `--packages-config`, and legacy `src/` metrics TOML fallback.

## [1.0.2]

### Changed
- Hardened core configuration, backup/restore, and intake relocation paths, including out-of-root operational directories and copy-verify-delete transfers.
- Expanded property-based tests (Hypothesis) and Windows/rare-edge test coverage (`RARE-01`/`02`/`03`/`06`, `GAP-10`, `TST-11`) while maintaining 100% statement and branch coverage.
- Aligned package and module versions and documentation for `1.0.2`.

## [1.0.1]

### Added
- Added multi-project registry support (`gen_desk_tools.toml`) enabling `gen-desk-tools` to target `gen-desk`, `gen-desk-tools`, and other registered projects/packages.

### Changed
- Split `gen-desk-tools` out from `gen-desk` so tooling can operate across multiple projects and packages rather than being tied to a single project layout.

## [1.0.0]

### Added
- Initial release of `gen-desk-tools` providing core workspace/backup utilities, backup management, coverage gap extraction, metrics reporting, README generation, script importing, structure scanning, and interactive menu tooling.
