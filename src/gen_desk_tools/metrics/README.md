<!--Path: src/gen_desk_tools/metrics/README.md-->
# Package Documentation (src/gen_desk_tools/metrics)

## Architectural Role
First-class code quality, coverage, and test suite telemetry package.

## Quality Gate & Verification Status
- **Quality Gate:** >= 95.0% Statement & Branch Coverage
- **Verification Suite:** `tests/test_gen_desk_tools/test_metrics/`
- **Operational Invariant:** In-memory verification, hermetic test isolation, zero warnings.

## Subpackages
- **[collectors/](collectors/README.md)**: Telemetry collectors for Radon, pytest coverage, AST analysis, mypy, and Ruff.
- **[exporters/](exporters/README.md)**: Telemetry exporters for Google Sheets sync and local JSON snapshots.

## Module Inventory & Descriptions

| Module        | Version         | Canonical Description                                                       |
| :------------ | :-------------- | :-------------------------------------------------------------------------- |
| `cli.py`      | `1.0.2+build.2` | Command-line interface and 7-stage pipeline orchestrator for gd-metrics.    |
| `config.py`   | `1.0.2+build.6` | Layered configuration loader for gd_metrics with 4-tier diagnostic logging. |
| `progress.py` | `1.0.2+build.2` | Real-time stage and file progress reporter for gd_metrics.                  |

## Public Exports & Consumption Contract
Exports: `BatchDefinition`, `MetricsConfig`, `ProgressReporter`, `__version__`, `load_config`, `resolve_batches`.

---
Generated dynamically by `gen_desk_tools.readme_gen` (`gd-readme`).
<!-- gdrm-hash: 6b55f4ea41977f3a -->
