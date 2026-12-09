<!--Path: src/gen_desk_tools/menu/README.md-->
# Package Documentation (src/gen_desk_tools/menu)

## Architectural Role
Public package facade for the GenDesk Tools layered interactive menu (gd-menu).

## Quality Gate & Verification Status
- **Quality Gate:** >= 95.0% Statement & Branch Coverage
- **Verification Suite:** `tests/test_gen_desk_tools/test_menu/`
- **Operational Invariant:** In-memory verification, hermetic test isolation, zero warnings.

## Module Inventory & Descriptions

| Module        | Version         | Canonical Description                                                         |
| :------------ | :-------------- | :---------------------------------------------------------------------------- |
| `cli.py`      | `1.0.2+build.1` | CLI parser, Layer 1 main menu loop, and entrypoint for gd-menu.               |
| `handlers.py` | `1.0.2+build.1` | Interactive console input, in-process CLI dispatch, and Layer 2 submenus.     |
| `session.py`  | `1.0.2+build.1` | Session state model, configuration loading, and logger lifecycle for gd-menu. |

## Public Exports & Consumption Contract
Exports: `VALID_MODES`, `MenuSession`, `build_parser`, `main`, `run_menu`.

---
Generated dynamically by `gen_desk_tools.readme_gen` (`gd-readme`).
<!-- gdrm-hash: c40ad09be06cfc9e -->
