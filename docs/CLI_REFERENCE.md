<!-- Path: docs/CLI_REFERENCE.md -->
# GenDesk Tools CLI Reference (`v1.1.0`)

Practical command-line guide for running **GenDesk Tools** (`gen-desk-tools`) across multi-project workspaces (`gen-desk`, `gen-desk-tools`, and registered projects). For subpackage module inventories and exported symbols, see each package's `README.md` under `src/gen_desk_tools/`.

---

## 1. Command Overview

| Command | Short Alias | Role |
| :--- | :--- | :--- |
| `gd-menu` | — | Layered interactive menu sharing session settings across tools |
| `gd-import` | `gsi` | Header-routed intake with Safe Backups and copy-verify-delete |
| `gd-backup` | — | Safe Backup snapshots, 4-section status audit, pruning, and restore |
| `gd-metrics` | — | 7-stage telemetry pipeline (Radon, `pytest-cov`, `mypy`, Ruff, hygiene, imports) |
| `gd-radon` | — | Combined Radon CC, MI, and RAW static analysis report |
| `gd-struct` | — | Workspace directory or Git-tracked file tree report |
| `gd-readme` | — | AST-driven package `README.md` renderer and manifest sync |
| `gd-gaps` | — | Line-numbered source context extractor for coverage gaps |

---

## 2. Universal & Shared Flags

All eight commands register the universal options from `gen_desk_tools.core.cli`:

* `--project <name>`: Select a `kebab-case` project entry from `gen_desk_tools.toml` (for example, `gen-desk` or `gen-desk-tools`).
* `--root <path>`: Override the workspace root directory explicitly. Passing conflicting `--root` and `--project` paths fails cleanly.
* `--config <path>`: Load GDT registry/configuration from a specified TOML file (or use `GDT_CONFIG` in the environment).
* `-v`, `--verbose`: Emit verbose console/log output.
* `-q`, `--quiet`: Suppress non-error stdout/progress output while preserving stderr errors and POSIX exit codes.
* `--debug`: Enable debug-level diagnostic logging.
* `--version`: Print the package/CLI version and exit.

> **Verbosity mutual exclusion:** `-q` / `--quiet`, `-v` / `--verbose`, and `--debug` are mutually exclusive on every CLI parser; combining them exits with status `2`.

### Scope & Safety Flag Groups

* **Scope & test inclusion (`gd-menu`, `gd-radon`, `gd-struct`, `gd-readme`):**
  * `--scope <target>`: Target a subsystem scope or mode (such as `gda`, `gen_desk`, `gd_tools` / `gdt`, `system`, `cli`, `src`, `git`, or `all`).
  * `--include-tests`: Include matching test directories alongside source paths where supported.
* **Mutating safety flags (`gd-import`, `gd-backup`, `gd-readme`):**
  * `-f`, `--force`: Bypass non-protected overwrite or clean prompts. Protected-domain files still receive a Safe Backup before overwrite.
  * `--no-prompts`: Skip interactive prompts in non-interactive runs without forcing destructive overwrites.

---

## 3. Report Output & Filenames

Report-generating commands write into the workspace's configured `reports_dir` (and `gd-metrics` can also sync to Google Sheets or write local JSON snapshots). CLI output-directory flags (`--reports-dir`, `-o` / `--output`, `-o` / `--output-dir`) are not used.

Generated report filenames follow a uniform timestamped pattern:

```text
<program>[_<scope>][_<batch>]_YYYYMMDD_HHMMSS.<ext>
```

* `<program>` is always present (for example, `gd-radon`, `gd-struct`, `gd-gaps`, or `gd-metrics`).
* `<scope>` and `<batch>` appear when applicable to the run.
* Timestamps use local `YYYYMMDD_HHMMSS` so repeated runs do not overwrite earlier snapshots.

---

## 4. Common Command Examples

### File Intake (`gd-import` / `gsi`)

```bash
# Ingest staged files into the default project (gen-desk) with verbose logging
gd-import -v

# Ingest staged files into gen-desk-tools and prompt to clean unparseable files
gd-import --project gen-desk-tools --clean -v

# Non-interactive run with quiet stdout for scripts or hooks
gd-import --project gen-desk-tools --no-prompts -q
```

### Backup Manager (`gd-backup`)

```bash
# Run the 4-section archive status audit
gd-backup --project gen-desk-tools -s

# Back up unbacked files in protected domains and prune expired snapshots
gd-backup --project gen-desk-tools -a -p

# Restore a single protected file from its latest archive snapshot or Git HEAD
gd-backup --project gen-desk-tools -r src/gen_desk_tools/menu/cli.py
```

### Static Analysis, Structure, Telemetry & Coverage Gaps

```bash
# Combined Radon report for gd_tools including tests, filtered to Grade C+
gd-radon --project gen-desk-tools --scope gd_tools --include-tests -n C

# Workspace directory tree up to depth 5
gd-struct --project gen-desk-tools --scope gd_tools -l 5

# Telemetry run without Google Sheets sync
gd-metrics --project gen-desk-tools --scope gd_tools --no-sheets

# Extract lines 110 through 125 from a source file
gd-gaps --project gen-desk-tools src/gen_desk_tools/metrics/config.py 110-125
```

### Package READMEs & Interactive Menu

```bash
# Sync manifest and regenerate package READMEs for gen-desk-tools
gd-readme --project gen-desk-tools --scope gdt --sync-manifest -v

# Launch the interactive menu scoped to gd_tools
gd-menu --project gen-desk-tools --scope gd_tools
```