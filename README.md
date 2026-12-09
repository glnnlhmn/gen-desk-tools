<!-- Path: README.md -->
# GenDesk Tools (`gen-desk-tools`)
[![CI Quality Gates](https://github.com/glnnlhmn/gen-desk-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/glnnlhmn/gen-desk-tools/actions/workflows/ci.yml)
Modular Python 3.13 developer and workstation automation suite supporting multi-project workflows (`gen-desk`, `gen-desk-tools`, and registered repositories) via a unified `gen_desk_tools.toml` registry.

## Development Approach & Authorship

This repository was built using an **AI-assisted engineering workflow**:
- **Human Project Manager (Design, Workflow & Quality Authority):** Defined the product vision, multi-project architecture, CLI contracts, Git/PR workflow, strict testing standards, and quantitative quality gates.
- **AI Collaborator (Implementation):** Generated the majority of the Python source code, refactoring passes, and test suites under human review, direction, and verification.

Every module and test suite is held to the same automated verification gates before merge.

---

## CLI Entrypoints

| Command      | Subpackage                       | Purpose                                                               |
|:-------------|:---------------------------------|:----------------------------------------------------------------------|
| `gd-menu`    | `gen_desk_tools.menu`            | Layered interactive console menu with shared session state            |
| `gsi`        | `gen_desk_tools.script_importer` | Header-routed file intake with copy-verify-delete and Safe Backups    |
| `gdb`        | `gen_desk_tools.backup_mgr`      | Safe Backup creation, 4-section audit, retention pruning, and restore |
| `gd-metrics` | `gen_desk_tools.metrics`         | Full telemetry pipeline (Radon, pytest, mypy, Ruff, hygiene, imports) |
| `gdradon`    | `gen_desk_tools.radon_report`    | Combined Radon CC/MI/RAW complexity and maintainability reports       |
| `gd-struct`  | `gen_desk_tools.structure`       | Scoped workspace directory structure reports                          |
| `gdrm`       | `gen_desk_tools.readme_gen`      | AST-driven package `README.md` generator with hash idempotency        |
| `gd-gaps`    | `gen_desk_tools.coverage_gaps`   | Context extractor for `pytest-cov` missing lines and branches         |

---

## Subpackage Documentation

All subpackage `README.md` files are generated and kept in sync via `gdrm`:

- [Package Root (`src/gen_desk_tools`)](src/gen_desk_tools/README.md)
- [Core Primitives (`src/gen_desk_tools/core`)](src/gen_desk_tools/core/README.md)
- [Backup Manager (`src/gen_desk_tools/backup_mgr`)](src/gen_desk_tools/backup_mgr/README.md)
- [Coverage Gaps (`src/gen_desk_tools/coverage_gaps`)](src/gen_desk_tools/coverage_gaps/README.md)
- [Metrics Pipeline (`src/gen_desk_tools/metrics`)](src/gen_desk_tools/metrics/README.md)
- [Radon Report (`src/gen_desk_tools/radon_report`)](src/gen_desk_tools/radon_report/README.md)
- [README Generator (`src/gen_desk_tools/readme_gen`)](src/gen_desk_tools/readme_gen/README.md)
- [Script Importer (`src/gen_desk_tools/script_importer`)](src/gen_desk_tools/script_importer/README.md)
- [Structure Reporter (`src/gen_desk_tools/structure`)](src/gen_desk_tools/structure/README.md)

---

## Code Quality Summary (`v1.0.2`)

| Gate / Metric                   | Status                                                                                          |
|:--------------------------------|:------------------------------------------------------------------------------------------------|
| **Statement & Branch Coverage** | **100.00%** (`pytest --cov=gen_desk_tools --cov-branch`)                                        |
| **Cyclomatic Complexity**       | **0 Grade C+ functions** (`radon cc src/gen_desk_tools -n C -s`)                                |
| **Linting & Formatting**        | **0 errors** (`ruff check` / `ruff format`)                                                     |
| **Static Type Checking**        | **0 errors** (`mypy src/gen_desk_tools tests/test_gen_desk_tools`)                              |
| **Layer & Hygiene Checks**      | **0 boundary or hygiene violations** (`gd-metrics`)                                             |
| **Property & Rare-Edge Tests**  | Active Hypothesis suites + Windows lock, `EXDEV`, UTF-8 BOM/CRLF, and `>10 MB` SHA-256 coverage |

For the full quality methodology, architectural layer rules, and milestone hardening log, see [Code Quality & Engineering Standards](docs/CODE_QUALITY.md).