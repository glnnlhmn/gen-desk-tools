<!--Path: src/gen_desk_tools/coverage_gaps/README.md-->
# Package Documentation (src/gen_desk_tools/coverage_gaps)

## Architectural Role
GenDesk Coverage Gaps package (gaps).

## Quality Gate & Verification Status
- **Quality Gate:** >= 95.0% Statement & Branch Coverage
- **Verification Suite:** `tests/test_gen_desk_tools/test_coverage_gaps/`
- **Operational Invariant:** In-memory verification, hermetic test isolation, zero warnings.

## Module Inventory & Descriptions

| Module         | Version         | Canonical Description                                                                 |
| :------------- | :-------------- | :------------------------------------------------------------------------------------ |
| `cli.py`       | `1.0.2+build.1` | Command-line interface entrypoint for GenDesk Coverage Gaps (gaps).                   |
| `extractor.py` | `1.0.2+build.1` | Line-range parser and coverage gap report generator for GenDesk Coverage Gaps (gaps). |

## Public Exports & Consumption Contract
Exports: `build_parser`, `generate_gap_report`, `main`, `parse_gap_range`, `run`.

---
Generated dynamically by `gen_desk_tools.readme_gen` (`gdrm`).
<!-- gdrm-hash: 030d14175cab5135 -->
