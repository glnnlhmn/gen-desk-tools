<!--Path: src/gen_desk_tools/readme_gen/README.md-->
# Package Documentation (src/gen_desk_tools/readme_gen)

## Architectural Role
AST-driven package README.md documentation generator package (gdrm).

## Quality Gate & Verification Status
- **Quality Gate:** >= 95.0% Statement & Branch Coverage
- **Verification Suite:** `tests/test_gen_desk_tools/test_readme_gen/`
- **Operational Invariant:** In-memory verification, hermetic test isolation, zero warnings.

## Module Inventory & Descriptions

| Module         | Version         | Canonical Description                                                                              |
| :------------- | :-------------- | :------------------------------------------------------------------------------------------------- |
| `cli.py`       | `1.0.2+build.2` | Command-line interface entrypoint for GenDesk README Generator (gd-readme).                        |
| `generator.py` | `1.0.2+build.3` | Package README.md rendering, auto-discovery, manifest sync, hash protection, and execution engine. |
| `parser.py`    | `1.0.2+build.1` | AST-driven metadata extraction for Python source modules.                                          |

## Public Exports & Consumption Contract
Exports: `DEFAULT_PACKAGES_REL_PATH`, `SCOPE_ALIASES`, `build_parser`, `compute_content_hash`, `extract_module_metadata`, `generate_package_readme`, `is_unmodified_generated_readme`, `load_package_definitions`, `main`, `prompt_overwrite`, `resolve_target_packages`, `run`.

---
Generated dynamically by `gen_desk_tools.readme_gen` (`gd-readme`).
<!-- gdrm-hash: f43a4fd46658c256 -->
