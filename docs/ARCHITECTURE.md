<!-- Path: docs/ARCHITECTURE.md -->
# GenDesk Tools Architecture Overview (`v1.1.0`)

High-level architectural map of **GenDesk Tools** (`gen-desk-tools`). Each subpackage under `src/gen_desk_tools/` maintains its own AST-generated `README.md` with module inventories, version tags, and exported symbols—this document focuses on system boundaries, registry routing, and cross-tool data flow.

## 1. Three-Tier Dependency Hierarchy

`gen-desk-tools` enforces a strict, acyclic 3-tier dependency flow across all packages:

```text
  Tier 1: Foundation (`gen_desk_tools.core`)
    └── Config loading, project root resolution, Safe Backups, CLI parsers, logging, workspace paths
          │
          ▼
  Tier 2: Domain Tools (Independent Peer Subpackages)
    ├── backup_mgr       (Safe Backup snapshots, 4-section status audit, pruning, restore)
    ├── coverage_gaps    (Line-numbered source context extraction for pytest-cov gaps)
    ├── metrics          (7-stage quality telemetry collectors and local/Sheets exporters)
    ├── radon_report     (Combined Radon CC, MI, and RAW static analysis reports)
    ├── readme_gen       (AST-driven package README.md renderer and manifest synchronizer)
    ├── script_importer  (Header-routed file intake with copy-verify-delete and Safe Backups)
    └── structure        (Workspace directory or Git-tracked tree structure reporter)
          │
          ▼
  Tier 3: Orchestration (`gen_desk_tools.menu` & package `__main__`)
    └── Interactive menu session state dispatching across Tier 2 CLI entrypoints
```

### Architectural Rules

* **Upward-only imports:** Tier 2 tools import exclusively from `core` (and standard/third-party libraries). Peer Tier 2 tools never import one another directly; cross-tool workflows compose at the CLI/subprocess level or through shared `core` contracts.
* **Uniform entrypoints:** Every subpackage exposes a `cli.py` (`build_parser()`, `run()`, `main()`) and `__main__.py`, ensuring identical behavior whether invoked via `gd-*` console scripts or `python -m gen_desk_tools.<pkg>`.

## 2. Multi-Project Registry & Workspace Routing

Rather than hardcoding paths for a single repository, `gen-desk-tools` acts as a multi-project control plane anchored by `gen_desk_tools.toml`:

1. **Project Registration (`kebab-case`):** Repositories such as `gen-desk` and `gen-desk-tools` are registered under `[projects.<name>]` in `gen_desk_tools.toml` (with `default_project` governing omitted `--project` flags).
2. **Layered Configuration Precedence:** `core.config` resolves settings predictably across workspace `pyproject.toml`, the package `gen_desk_tools.toml` registry, tool-specific TOML files (such as `config/metrics.toml`), `GDT_CONFIG` / `--config` overrides, and runtime CLI arguments.
3. **Hermetic Operational Directories:** Archives (`archive_dir`), logs (`logs_dir`), reports (`reports_dir`), and temporary test workspaces (`gtemp_dir`) resolve cleanly either inside a project root or to out-of-root workstation paths without polluting tracked source trees.

## 3. Core Operational Flows

### Safe File Intake (`gd-import` / `gsi`)

```text
  Shared Downloads Dir ──▶ Parse Routing Header ──▶ Protected Domain? ──Yes──▶ Safe Backup (core.backup)
                                                          │                            │
                                                          No ◄─────────────────────────┘
                                                          ▼
                                             Atomic Copy ──▶ SHA-256 Verify ──▶ Delete Staged Source
```

* Files staged in the shared downloads folder declare their destination on Line 1 via routing headers (`# Path: ...` or `<!-- Path: ... -->`).
* Protected domains (defined in `gen_desk_tools.toml`) always trigger an immutable timestamped snapshot via `core.backup` before overwrite—even when `--force` is passed.

### Quality Telemetry Pipeline (`gd-metrics`)

* **Collectors (`metrics/collectors/`):** Gather Radon CC/MI/RAW metrics, `pytest-cov` line/branch coverage, `mypy` diagnostics, Ruff diagnostics, module hygiene checks (`__version__`, docstrings, `README.md` registration), and import-boundary rules.
* **Exporters (`metrics/exporters/`):** Normalize findings into consistent tabular payloads exported to timestamped local JSON reports (`gd-metrics_YYYYMMDD_HHMMSS.json`) and optional Google Sheets workbooks.

### AST Documentation Sync (`gd-readme`)

* Parses module docstrings, `__version__`, `__all__`, classes, and functions using Python's `ast` module and updates package `README.md` files idempotently via embedded `gdrm-hash` markers, keeping documentation aligned with code without manual editing.