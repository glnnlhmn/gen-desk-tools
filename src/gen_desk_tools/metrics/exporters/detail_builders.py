"""Path: src/gen_desk_tools/metrics/exporters/detail_builders.py

Detail tab row-matrix builders (Tabs 2 through 9) for gd_metrics telemetry.

Operational Role:
    Formats per-file Radon/coverage telemetry, worst-first complexity and
    maintainability hotspots, pytest marker and fixture maps, mypy/Ruff
    diagnostics, module hygiene audits, and violation-first import graphs
    into 2D row matrices for Google Sheets and local JSON export.

Functions:
    build_raw_and_hotspot_rows: Build Raw_Module_Telemetry and CC_MI_Hotspots rows.
    build_pytest_rows: Build Test_Markers_Summary and Conftest_Fixture_Map rows.
    build_diagnostic_rows: Build Mypy_Diagnostics and Ruff_Diagnostics rows.
    build_hygiene_and_import_rows: Build Module_Hygiene_Audit and Import_Dependency_Graph rows.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from gen_desk_tools.metrics.collectors.coverage_collector import FileCoverageMetrics
from gen_desk_tools.metrics.collectors.hygiene_collector import ModuleHygieneRecord
from gen_desk_tools.metrics.collectors.import_collector import ImportEdgeRecord
from gen_desk_tools.metrics.collectors.mypy_collector import MypyDiagnostic
from gen_desk_tools.metrics.collectors.pytest_analyzer import PytestSuiteAnalysis
from gen_desk_tools.metrics.collectors.radon_collector import FileRadonMetrics
from gen_desk_tools.metrics.collectors.ruff_collector import RuffDiagnostic

__version__ = "1.0.1+build.3"

__all__ = [
    "build_diagnostic_rows",
    "build_hygiene_and_import_rows",
    "build_pytest_rows",
    "build_raw_and_hotspot_rows",
]

# Canonical column headers for Tabs 2 through 9.
_RAW_HEADER: list[str] = [
    "Batch",
    "File Path",
    "LOC",
    "LLOC",
    "SLOC",
    "Blank",
    "Cmt",
    "Doc",
    "Doc%",
    "MI Score",
    "MI Grade",
    "Max CC",
    "Max CC Symbol",
    "Total Cov%",
    "Missing Lines",
]

_HOTSPOT_HEADER: list[str] = [
    "Category",
    "Batch",
    "File Path",
    "Line",
    "Kind",
    "Symbol",
    "Score",
    "Grade",
]

_MARKER_HEADER: list[str] = [
    "Batch",
    "Test File",
    "Tests",
    "Unmarked",
    "unit",
    "regression",
    "integration",
    "integrity",
    "smoke",
    "Unregistered Markers",
    "Smoke Inflation",
    "Parse Error",
]

_FIXTURE_HEADER: list[str] = [
    "Conftest Path",
    "Scope Dir",
    "Fixture Name",
    "Line",
    "Scope",
    "Autouse",
    "Parameterized",
    "Reuse Count",
    "Consumer Files",
    "Unused",
    "Shadowed",
    "Shadowed By",
]

_HYGIENE_HEADER: list[str] = [
    "Batch",
    "File Path",
    "Path Header OK",
    "Version",
    "PEP440 Valid",
    "Has __all__",
    "Future Annotations",
    "README Listed",
    "Test File Exists",
    "Hygiene Flags",
]

_IMPORT_HEADER: list[str] = [
    "Batch",
    "Source Module",
    "Imported Module",
    "Source Layer",
    "Target Layer",
    "Boundary Violation",
    "Violation Reason",
]


def build_raw_and_hotspot_rows(
    file_metrics: tuple[FileRadonMetrics, ...],
    coverage_map: Mapping[str, FileCoverageMetrics],
) -> tuple[list[list[Any]], list[list[Any]]]:
    """Build Raw_Module_Telemetry and worst-first sorted CC_MI_Hotspots tab rows.

    Sorts CC >= 11 hotspots descending by complexity and MI < A modules
    ascending by maintainability score so worst offenders appear first.

    Args:
        file_metrics: Per-file Radon telemetry records across all active batches.
        coverage_map: Mapping from POSIX file path to pytest-cov coverage data.

    Returns:
        Two-tuple of (raw_telemetry_rows, hotspot_rows) with header rows included.
    """
    raw_rows: list[list[Any]] = [list(_RAW_HEADER)]
    cc_rows: list[list[Any]] = []
    mi_rows: list[list[Any]] = []

    # --- Format Per-File Telemetry & Collect Hotspots ---
    for item in file_metrics:
        cov = coverage_map.get(item.file_path)
        cov_pct: Any = cov.total_cov_pct if cov is not None else "N/A"
        missing = cov.missing_lines if cov is not None else "-"
        raw_rows.append(
            [
                item.batch_id,
                item.file_path,
                item.loc,
                item.lloc,
                item.sloc,
                item.blank,
                item.comments,
                item.docstrings,
                item.doc_pct,
                item.mi_score,
                item.mi_grade,
                item.max_cc,
                item.max_cc_symbol,
                cov_pct,
                missing,
            ]
        )
        for hotspot in item.hotspots:
            cc_rows.append(
                [
                    "CC >= 11",
                    hotspot.batch_id,
                    hotspot.file_path,
                    hotspot.lineno,
                    hotspot.kind,
                    hotspot.symbol,
                    hotspot.complexity,
                    hotspot.grade,
                ]
            )
        if item.mi_grade != "A":
            mi_rows.append(
                [
                    "MI < A",
                    item.batch_id,
                    item.file_path,
                    1,
                    "MOD",
                    item.file_path,
                    item.mi_score,
                    item.mi_grade,
                ]
            )

    # Order CC hotspots highest-complexity first, then MI hotspots lowest-score first.
    cc_rows.sort(key=lambda row: (-row[6], row[1], row[2], row[3]))
    mi_rows.sort(key=lambda row: (row[6], row[1], row[2]))
    return raw_rows, [list(_HOTSPOT_HEADER), *cc_rows, *mi_rows]


def build_pytest_rows(
    suite_analysis: PytestSuiteAnalysis,
) -> tuple[list[list[Any]], list[list[Any]]]:
    """Build Test_Markers_Summary and priority-sorted Conftest_Fixture_Map tab rows.

    Orders fixtures so unused and shadowed definitions surface at the top of
    Conftest_Fixture_Map for immediate audit visibility.

    Args:
        suite_analysis: Parsed pytest marker and conftest fixture analysis.

    Returns:
        Two-tuple of (marker_summary_rows, fixture_map_rows) with headers.
    """
    # --- Tab 4: Test_Markers_Summary ---
    marker_rows: list[list[Any]] = [list(_MARKER_HEADER)]
    for ms in suite_analysis.marker_summaries:
        marker_rows.append(
            [
                ms.batch_id,
                ms.file_path,
                ms.test_count,
                ms.unmarked_count,
                ms.unit_count,
                ms.regression_count,
                ms.integration_count,
                ms.integrity_count,
                ms.smoke_count,
                ", ".join(ms.unregistered_markers),
                "YES" if ms.smoke_inflation else "NO",
                ms.parse_error,
            ]
        )

    # --- Tab 5: Conftest_Fixture_Map ---
    fixture_rows: list[list[Any]] = [list(_FIXTURE_HEADER)]
    sorted_fixtures = sorted(
        suite_analysis.fixtures,
        key=lambda item: (
            not item.is_unused,
            not item.is_shadowed,
            item.conftest_path,
            item.lineno,
        ),
    )
    for fixture_rec in sorted_fixtures:
        fixture_rows.append(
            [
                fixture_rec.conftest_path,
                fixture_rec.scope_dir,
                fixture_rec.name,
                fixture_rec.lineno,
                fixture_rec.fixture_scope,
                "YES" if fixture_rec.autouse else "NO",
                "YES" if fixture_rec.parameterized else "NO",
                fixture_rec.reuse_count,
                fixture_rec.consumer_file_count,
                "YES" if fixture_rec.is_unused else "NO",
                "YES" if fixture_rec.is_shadowed else "NO",
                ", ".join(fixture_rec.shadowed_by),
            ]
        )
    return marker_rows, fixture_rows


def build_diagnostic_rows(
    mypy_diagnostics: tuple[MypyDiagnostic, ...],
    ruff_diagnostics: tuple[RuffDiagnostic, ...],
) -> tuple[list[list[Any]], list[list[Any]]]:
    """Build Mypy_Diagnostics and Ruff_Diagnostics tab rows.

    Args:
        mypy_diagnostics: Collected mypy type-check diagnostic records.
        ruff_diagnostics: Collected Ruff lint diagnostic records.

    Returns:
        Two-tuple of (mypy_rows, ruff_rows) with header rows included.
    """
    # --- Tab 6: Mypy_Diagnostics ---
    mypy_rows: list[list[Any]] = [
        ["Batch", "File Path", "Line", "Severity", "Error Code", "Message"]
    ]
    for mypy_diag in mypy_diagnostics:
        mypy_rows.append(
            [
                mypy_diag.batch_id,
                mypy_diag.file_path,
                mypy_diag.lineno,
                mypy_diag.severity,
                mypy_diag.error_code,
                mypy_diag.message,
            ]
        )

    # --- Tab 7: Ruff_Diagnostics ---
    ruff_rows: list[list[Any]] = [
        ["Batch", "File Path", "Line", "Col", "Rule Code", "Message", "Fixable"]
    ]
    for ruff_diag in ruff_diagnostics:
        ruff_rows.append(
            [
                ruff_diag.batch_id,
                ruff_diag.file_path,
                ruff_diag.lineno,
                ruff_diag.col,
                ruff_diag.rule_code,
                ruff_diag.message,
                "YES" if ruff_diag.fixable else "NO",
            ]
        )
    return mypy_rows, ruff_rows


def build_hygiene_and_import_rows(
    hygiene_records: tuple[ModuleHygieneRecord, ...],
    import_edges: tuple[ImportEdgeRecord, ...],
) -> tuple[list[list[Any]], list[list[Any]]]:
    """Build Module_Hygiene_Audit and violation-first Import_Dependency_Graph tab rows.

    Sorts import edges so architectural boundary violations appear at the top
    of Import_Dependency_Graph before compliant internal and third-party edges.

    Args:
        hygiene_records: Collected per-file module hygiene audit records.
        import_edges: Collected directed import dependency graph edges.

    Returns:
        Two-tuple of (hygiene_rows, import_graph_rows) with header rows included.
    """
    # --- Tab 8: Module_Hygiene_Audit ---
    hygiene_rows: list[list[Any]] = [list(_HYGIENE_HEADER)]
    for rec in hygiene_records:
        hygiene_rows.append(
            [
                rec.batch_id,
                rec.file_path,
                "YES" if rec.path_header_ok else "NO",
                rec.version,
                "YES" if rec.pep440_valid else "NO",
                "YES" if rec.has_all else "NO",
                "YES" if rec.has_future_annotations else "NO",
                "YES" if rec.readme_listed else "NO",
                "YES" if rec.test_file_exists else "NO",
                ", ".join(rec.hygiene_flags),
            ]
        )

    # --- Tab 9: Import_Dependency_Graph ---
    import_rows: list[list[Any]] = [list(_IMPORT_HEADER)]
    sorted_edges = sorted(
        import_edges,
        key=lambda item: (
            not item.boundary_violation,
            item.batch_id,
            item.source_module,
            item.imported_module,
        ),
    )
    for edge in sorted_edges:
        import_rows.append(
            [
                edge.batch_id,
                edge.source_module,
                edge.imported_module,
                edge.source_layer,
                edge.target_layer,
                "YES" if edge.boundary_violation else "NO",
                edge.violation_reason,
            ]
        )
    return hygiene_rows, import_rows
