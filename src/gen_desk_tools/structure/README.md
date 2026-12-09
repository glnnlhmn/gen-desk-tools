<!--Path: src/gen_desk_tools/structure/README.md-->
# Package Documentation (src/gen_desk_tools/structure)

## Architectural Role
GenDesk Structure package (gd-struct).

## Quality Gate & Verification Status
- **Quality Gate:** >= 95.0% Statement & Branch Coverage
- **Verification Suite:** `tests/test_gen_desk_tools/test_structure/`
- **Operational Invariant:** In-memory verification, hermetic test isolation, zero warnings.

## Module Inventory & Descriptions

| Module       | Version         | Canonical Description                                                          |
| :----------- | :-------------- | :----------------------------------------------------------------------------- |
| `cli.py`     | `1.0.2+build.2` | Command-line interface entrypoint for GenDesk Structure (gd-struct).           |
| `scanner.py` | `1.0.2+build.2` | Directory tree scanner and report generator for GenDesk Structure (gd-struct). |

## Public Exports & Consumption Contract
Exports: `DEFAULT_MAX_DEPTH`, `MANDATORY_EXCLUSIONS`, `MODE_TARGETS`, `build_git_tree`, `build_parser`, `build_tree`, `generate_structure_report`, `main`, `resolve_mode`, `run`.

---
Generated dynamically by `gen_desk_tools.readme_gen` (`gd-readme`).
<!-- gdrm-hash: fc571c52c789bc76 -->
