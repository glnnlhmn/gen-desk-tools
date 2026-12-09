<!--Path: src/gen_desk_tools/radon_report/README.md-->
# Package Documentation (src/gen_desk_tools/radon_report)

## Architectural Role
Combined Radon static analysis report package (gdradon).

## Quality Gate & Verification Status
- **Quality Gate:** >= 95.0% Statement & Branch Coverage
- **Verification Suite:** `tests/test_gen_desk_tools/test_radon_report/`
- **Operational Invariant:** In-memory verification, hermetic test isolation, zero warnings.

## Module Inventory & Descriptions

| Module       | Version         | Canonical Description                                                                |
| :----------- | :-------------- | :----------------------------------------------------------------------------------- |
| `cli.py`     | `1.0.2+build.2` | Command-line interface entrypoint for GenDesk Radon Report (gd-radon).               |
| `scanner.py` | `1.0.2+build.2` | Combined Radon static analysis report generator (CC, MI, and RAW) for GenDesk Tools. |

## Public Exports & Consumption Contract
Exports: `DEFAULT_MAX_DEPTH`, `MODE_TARGETS`, `__version__`, `build_combined_radon_report`, `build_parser`, `format_radon_section`, `generate_radon_report`, `main`, `run`.

---
Generated dynamically by `gen_desk_tools.readme_gen` (`gd-readme`).
<!-- gdrm-hash: 0f6c8ffd5ef105ba -->
