<!-- Path: README.md -->

# GenDesk Tools (`gen-desk-tools`)

[![CI Quality Gates](https://github.com/glnnlhmn/gen-desk-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/glnnlhmn/gen-desk-tools/actions/workflows/ci.yml)

Modular Python 3.13 developer and workstation automation suite supporting multi-project workflows (`gen-desk`, `gen-desk-tools`, and registered repositories) through a shared `gen_desk_tools.toml` registry. Changes are detailed here: [CHANGELOG.md](CHANGELOG.md).

---

## CLI Entrypoints

| Command | Subpackage | Purpose |
| :--- | :--- | :--- |
| `gd-backup` | `backup_mgr` | Safe Backup snapshots, 4-section status audit, pruning, and restore |
| `gd-gaps` | `coverage_gaps` | Context extractor for `pytest-cov` missing lines and branches |
| `gd-import` (`gsi`) | `script_importer` | Header-routed file intake with copy-verify-delete and Safe Backups |
| `gd-menu` | `menu` | Layered interactive console menu with shared session state |
| `gd-metrics` | `metrics` | Full telemetry pipeline (Radon, `pytest-cov`, `mypy`, Ruff, hygiene, imports) |
| `gd-radon` | `radon_report` | Combined Radon CC, MI, and RAW complexity and maintainability reports |
| `gd-readme` | `readme_gen` | AST-driven package documentation generator with hash idempotency |
| `gd-struct` | `structure` | Scoped workspace directory structure reports |

---

## Quick Start

Install in editable mode and start with the interactive menu or a single command:

```bash
pip install --no-build-isolation --no-deps -e .
gd-menu
gd-import --project gen-desk-tools -v
gd-metrics --project gen-desk-tools --no-sheets
```

---

## Documentation Index

Guides and project notes live in `docs/` (with the changelog at the repository root):

| Guide | What It Covers |
| :--- | :--- |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | Three-tier boundaries, registry routing, and cross-tool data flow |
| [CHANGELOG](CHANGELOG.md) | Release-by-release history across versions, including adding the changelog |
| [CLI_REFERENCE](docs/CLI_REFERENCE.md) | Commands, shared flags, verbosity rules, and timestamped reports |
| [CODE_QUALITY](docs/CODE_QUALITY.md) | Quality gates, layer rules, rare-edge test cases, and release discipline |
| [PROJECT_HISTORY](docs/PROJECT_HISTORY.md) | Background on why the tools were built and how AI and PM guardrails work together |
| [RELEASE_CHECKLIST](docs/RELEASE_CHECKLIST.md) | Release verification steps, version alignment, and tagging checklist |
| [TESTING_AND_SKILLS_GUIDE](docs/TESTING_AND_SKILLS_GUIDE.md) | Test suite layout, shared fixtures, Hypothesis tests, and AI skill guardrails |
| [TROUBLESHOOTING](docs/TROUBLESHOOTING.md) | Fixes for missing scripts, file locks, skipped intake files, and config errors |
| [WORKFLOW_AND_GIT_PRACTICES](docs/WORKFLOW_AND_GIT_PRACTICES.md) | Issue-to-PR flow, Conventional Commits, build tags, and Drive hygiene |

---

## Package Index

Subpackage guides live under `src/gen_desk_tools/` and are kept in sync with `gd-readme`:

| Package | Role |
| :--- | :--- |
| [backup_mgr](src/gen_desk_tools/backup_mgr/README.md) | Safe Backup snapshots, 4-section status audits, pruning, and restoration |
| [core](src/gen_desk_tools/core/README.md) | Config loading, project root resolution, Safe Backups, CLI flags, logging, and workspace paths |
| [coverage_gaps](src/gen_desk_tools/coverage_gaps/README.md) | Line-numbered source context extraction for missing coverage lines and branches |
| [gen_desk_tools](src/gen_desk_tools/README.md) | Top-level package overview and shared module entrypoints |
| [menu](src/gen_desk_tools/menu/README.md) | Layered interactive console menu (`cli`, `actions`, `display`, `state`, `runners`) |
| [metrics](src/gen_desk_tools/metrics/README.md) | Telemetry orchestration across Radon, coverage, types, linting, hygiene, and imports |
| [radon_report](src/gen_desk_tools/radon_report/README.md) | Combined Radon cyclomatic complexity, maintainability, and raw metrics reports |
| [readme_gen](src/gen_desk_tools/readme_gen/README.md) | AST-driven package documentation rendering and manifest synchronization |
| [script_importer](src/gen_desk_tools/script_importer/README.md) | Header-routed file intake with copy-verify-delete and protected backups |
| [structure](src/gen_desk_tools/structure/README.md) | Workspace directory and Git-tracked file tree reporting |

---

## Quality Gates (`v1.1.0`)

Automated checks run locally and in GitHub Actions CI:

| Gate | Requirement |
| :--- | :--- |
| **Statement & Branch Coverage** | **100.00%** across `src/gen_desk_tools` |
| **Cyclomatic Complexity** | **0 Grade C+ blocks** (`CC <= 10`) |
| **Documentation Density** | **>= 20%** combined comments and docstrings relative to SLOC |
| **Lint & Formatting** | **0 errors** (`ruff check` and `ruff format --check`) |
| **Static Type Safety** | **0 errors** (`mypy`) |
| **Layer & Hygiene Checks** | **0 boundary or hygiene violations** (`gd-metrics`) |