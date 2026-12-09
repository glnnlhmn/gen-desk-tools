# Testing Strategy & AI Skill Guardrails (`v1.1.0`)

Operational guide to how **GenDesk Tools** (`gen-desk-tools`) pairs strict automated test gates with reusable AI skills and a Product/Engineering Manager decision-table workflow so generated code passes validation cleanly on the first pass.

---

## 1. Quantitative Quality Gates

Every module and test suite in `gen-desk-tools` is held to non-negotiable local and CI bars before merge:

| Gate | Requirement | Enforcement Command |
| :--- | :--- | :--- |
| **Statement & Branch Coverage** | **100.00%** across `src/gen_desk_tools` | `pytest --cov=gen_desk_tools --cov-branch --cov-fail-under=100` |
| **Cyclomatic Complexity** | **0 Grade C+ blocks** (`CC <= 10`) | `radon cc src/gen_desk_tools -s -a -n C` |
| **Maintainability Index** | **Grade A** (`MI >= 35.0`, target `>= 50.0`) | `radon mi src/gen_desk_tools -s` |
| **Static Type Safety** | **0 errors** (strict `mypy`) | `mypy src/ tests/` |
| **Lint & Formatting** | **0 errors** | `ruff check src/ tests/` and `ruff format --check src/ tests/` |
| **Cross-Platform CI** | Green matrix on Linux & Windows | GitHub Actions (`ubuntu-latest`, `windows-latest`, Python `3.13`) |

---

## 2. Test Suite Organization & Shared Fixtures

Tests mirror `src/gen_desk_tools/` under `tests/test_gen_desk_tools/` and follow a consistent internal grouping layout (`GROUP 1: Smoke` -> `GROUP 2: Core Logic` -> `GROUP 3: Edge Cases` -> `GROUP 4: Error Handling` -> `GROUP 5: Filesystem & CLI Integration` -> `GROUP 6: Integrity & Property Invariants`).

### Shared `conftest.py` Discipline

To avoid duplicated workspace scaffolding across subpackages:

* **Root `tests/conftest.py`:** Provides shared multi-project workspace fixtures (`gdt_workspace`), common TOML registry builders, and global cleanup hooks.
* **Subpackage `conftest.py`:** Holds domain-specific fixtures (such as sample Radon payloads, mock Sheets clients, or pre-staged intake files) shared across that subpackage's test modules.
* **Windows File-Lock Hygiene:** Tests exercising CLI loggers (`gd-import`, `gd-backup`, etc.) detach and close file handlers during teardown so Windows `tmp_path` cleanup never raises `PermissionError`.

---

## 3. Rare-Edge Cases & Property-Based Testing

Reaching 100% line and branch coverage is a floor, not the finish line. During design and review, rare or platform-specific failure modes are explicitly evaluated and logged in `docs/CODE_QUALITY.md` (`RARE-*` and `GAP-*` items) to decide whether a dedicated regression test is warranted:

* **Cross-drive & filesystem boundaries (`EXDEV`):** Testing fallback copy/replace paths when atomic rename crosses drive letters or mount points.
* **Encoding & line-ending variants:** Verifying header parsing and TOML/Markdown handling under UTF-8 BOM, CRLF line endings, and corrupt binary inputs.
* **Large-file streaming integrity:** Confirming chunked SHA-256 verification (`_sha256_file`) on `>10 MB` payloads without excessive memory use.
* **Property-based invariants (Hypothesis):** Exercising path normalization, version parsing, and header extraction across generated edge inputs to catch assumptions hand-written examples miss.

---

## 4. Steering AI with Gemini Skills & Decision Tables

### Preventing Common AI Drift via Skills

Without explicit guardrails, AI-assisted coding tends to drift in predictable ways across multi-file sessions:

1. **Duplicate test setup:** Re-creating temporary directories and TOML fixtures inside individual test files instead of lifting them into `conftest.py`.
2. **Docstring erosion:** Shortening module/function docstrings or omitting `Operational Role`, `Classes`, and `Functions` sections during refactors.
3. **Complexity creep:** Packing validation, I/O, and formatting into a single `run()` or `main()` function that crosses `CC > 10`.
4. **Routing & version drift:** Forgetting Line-1 routing headers (`# Path: ...` or `<!-- Path: ... -->`) or PEP 440 `+build.#` increments.

Encoding these rules into reusable **Gemini skills** sets the house standards upfront—before code is written—so drafts arrive aligned with `ruff`, `mypy`, Radon, and `gd-readme` expectations.

### The PM Decision-Table Workflow

When `gd-metrics`, `gd-radon`, or `gd-gaps` surfaces hotspots or coverage gaps, fixes follow a structured review loop rather than blind auto-patching:

1. **Collect structured telemetry:** Run `gd-metrics` or `gd-radon` to turn raw tool output into compact, uniform rows.
2. **Build a decision table:** Have AI list each issue alongside 2–3 distinct refactoring or testing options, trade-offs, and a recommendation.
3. **Review and select:** Evaluate the trade-offs from a product/engineering-management perspective—checking scope, maintainability, and risk—before approving implementation.
4. **Verify in small PR slices:** Land the approved change in a focused branch and verify all automated gates locally and in GitHub Actions CI.