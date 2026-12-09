<!--Path: src/gen_desk_tools/script_importer/README.md-->
# Package Documentation (src/gen_desk_tools/script_importer)

## Architectural Role
Hermetic script and asset intake pipeline package (gsi).

## Quality Gate & Verification Status
- **Quality Gate:** >= 95.0% Statement & Branch Coverage
- **Verification Suite:** `tests/test_gen_desk_tools/test_script_importer/`
- **Operational Invariant:** In-memory verification, hermetic test isolation, zero warnings.

## Module Inventory & Descriptions

| Module       | Version         | Canonical Description                                                            |
| :----------- | :-------------- | :------------------------------------------------------------------------------- |
| `cli.py`     | `1.0.2+build.2` | Command-line interface entrypoint for GenDesk Script Importer (gd-import / gsi). |
| `headers.py` | `1.0.2+build.1` | Multi-format routing header parser for GenDesk Script Importer (gsi).            |
| `intake.py`  | `1.0.2+build.4` | Hermetic file intake orchestrator for GenDesk Script Importer (gd-import / gsi). |

## Public Exports & Consumption Contract
Exports: `build_parser`, `main`, `parse_metadata_header`, `run_intake`.

---
Generated dynamically by `gen_desk_tools.readme_gen` (`gd-readme`).
<!-- gdrm-hash: 457c352a936be062 -->
