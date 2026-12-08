<!-- Path: docs/CODE_QUALITY.md -->
# Code Quality & Engineering Standards (`gen-desk-tools` v1.0.2)

This document details the automated quality gates, architectural invariants, and testing standards enforced across `gen-desk-tools`.

## 1. Quantitative Quality Gates

Every pull request must pass all gates with zero regressions:

| Tool / Gate | Command | Required Standard |
| :--- | :--- | :--- |
| **Ruff Format** | `ruff format --check src/gen_desk_tools tests/test_gen_desk_tools` | 100% formatted (line length 100) |
| **Ruff Lint** | `ruff check src/gen_desk_tools tests/test_gen_desk_tools` | 0 warnings / 0 errors |
| **Mypy** | `mypy src/gen_desk_tools tests/test_gen_desk_tools` | 0 errors, 0 unused ignores |
| **Pytest Coverage** | `pytest tests/test_gen_desk_tools -v --cov=gen_desk_tools --cov-branch` | **100.00%** statement & branch coverage |
| **Radon Complexity** | `radon cc src/gen_desk_tools -n C -s` | **0 Grade C+ functions** (all Grade A/B) |
| **Radon Maintainability** | `radon mi src/gen_desk_tools -s` | Grade A across all modules |

---

## 2. Architectural & Layer Boundaries

`gen-desk-tools` enforces a strict 3-tier internal dependency flow verified by `gd-metrics`:

1. **`core/` (Tier 0):** Shared primitives (`config`, `workspace`, `backup`, `cli`, `logging`, `process`). Must never import from tool subpackages or `menu.py`.
2. **Tool Subpackages (Tier 1):** `backup_mgr`, `coverage_gaps`, `metrics`, `radon_report`, `readme_gen`, `script_importer`, `structure`. May import from `core/` and their own internal submodules.
3. **`menu.py` & `__main__.py` (Tier 2):** Interactive console orchestrator dispatching Tier 1 CLIs in-process.

### Configuration & Multi-Project Routing
- All tools resolve project roots and operational directories (`archive_dir`, `logs_dir`, `reports_dir`, `download_dir`) from `gen_desk_tools.toml` using `kebab-case` project keys (`gen-desk`, `gen-desk-tools`).
- `--project` selects the target project; `--root` overrides the workspace location independently, and conflicting `--root` + `--project` combinations fail cleanly.

---

## 3. Testing Standards & Hardening Coverage

The test suite mirrors `src/gen_desk_tools/` under `tests/test_gen_desk_tools/` with 100% module parity and strict pytest marker discipline (`unit`, `regression`, `integration`, `integrity`, `smoke`):

- **Property-Based Testing (Hypothesis):** Active across `core/config`, `backup_mgr/restorer` (`parse_restore_list`), and `coverage_gaps/extractor` (`parse_gap_range`).
- **Windows & Rare-Edge Hardening (Milestone 3):**
  - `RARE-01`: Windows `PermissionError` / file-lock contention during `gsi` copy and source cleanup.
  - `RARE-02`: Cross-drive `EXDEV` rename boundary during copy-verify-delete relocation.
  - `RARE-03`: UTF-8 BOM (`utf-8-sig`) and CRLF line endings on `.py`, `.md`, and `.json` routing headers.
  - `RARE-06`: Multi-chunk (`>10 MB`) `_sha256_file` digest parity.
  - `GAP-10`: `backup_mgr/restorer` recreation of deleted parent directories and clean `PermissionError`/`OSError` reporting.
  - `TST-11`: Shared `close_tool_loggers` (autouse Windows file-handle teardown) and `write_gdt_registry` hoisted to root `tests/test_gen_desk_tools/conftest.py`.

---

## 4. Versioning & Release Discipline

- Package release version in `pyproject.toml` follows semantic versioning (`1.0.2`).
- Module-level `__version__` strings follow PEP 440 local build counters (`1.0.2+build.1`).
- Package `README.md` files are regenerated via `gdrm --project gen-desk-tools --scope gdt -f` after version bumps so documentation and module metadata stay aligned.