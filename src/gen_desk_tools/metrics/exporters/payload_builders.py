"""Path: src/gen_desk_tools/metrics/exporters/payload_builders.py

Public facade assembling 2D row matrices for all nine gd_metrics telemetry tabs.

Operational Role:
    Defines the canonical nine-tab Google Sheets schema order (TAB_NAMES) and
    delegates row-matrix assembly to focused tab-family builders in
    scorecard_builders.py (Tab 1) and detail_builders.py (Tabs 2-9) for local
    JSON export and live worksheet synchronization.

Functions:
    build_sheet_payloads: Assemble 2D row matrices for all nine telemetry tabs.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from gen_desk_tools.metrics.collectors.coverage_collector import FileCoverageMetrics
from gen_desk_tools.metrics.collectors.hygiene_collector import ModuleHygieneRecord
from gen_desk_tools.metrics.collectors.import_collector import ImportEdgeRecord
from gen_desk_tools.metrics.collectors.mypy_collector import MypyDiagnostic
from gen_desk_tools.metrics.collectors.pytest_analyzer import PytestSuiteAnalysis
from gen_desk_tools.metrics.collectors.radon_collector import BatchRadonRollup, FileRadonMetrics
from gen_desk_tools.metrics.collectors.ruff_collector import RuffDiagnostic
from gen_desk_tools.metrics.exporters.detail_builders import (
    build_diagnostic_rows,
    build_hygiene_and_import_rows,
    build_pytest_rows,
    build_raw_and_hotspot_rows,
)
from gen_desk_tools.metrics.exporters.scorecard_builders import build_master_rows

__version__ = "1.0.2+build.1"

__all__ = [
    "TAB_NAMES",
    "build_sheet_payloads",
]

# Canonical tab order matching the 9-tab Google Sheets telemetry workbook.
TAB_NAMES = (
    "Master_Scorecard",
    "Raw_Module_Telemetry",
    "CC_MI_Hotspots",
    "Test_Markers_Summary",
    "Conftest_Fixture_Map",
    "Mypy_Diagnostics",
    "Ruff_Diagnostics",
    "Module_Hygiene_Audit",
    "Import_Dependency_Graph",
)


def build_sheet_payloads(
    rollups: tuple[BatchRadonRollup, ...],
    file_metrics: tuple[FileRadonMetrics, ...],
    coverage_map: Mapping[str, FileCoverageMetrics],
    suite_analysis: PytestSuiteAnalysis,
    *,
    mypy_diagnostics: tuple[MypyDiagnostic, ...] = (),
    ruff_diagnostics: tuple[RuffDiagnostic, ...] = (),
    hygiene_records: tuple[ModuleHygieneRecord, ...] = (),
    import_edges: tuple[ImportEdgeRecord, ...] = (),
) -> dict[str, list[list[Any]]]:
    """Assemble 2D row matrices for all nine Google Sheets telemetry tabs.

    Returns a dictionary keyed by TAB_NAMES where each value is a header-first
    2D list ready for gspread worksheet updates or JSON serialization.
    """
    # --- Tab 1: Master Scorecard ---
    master_rows = build_master_rows(
        rollups,
        file_metrics,
        coverage_map,
        suite_analysis,
        mypy_diagnostics,
        ruff_diagnostics,
        hygiene_records,
        import_edges,
    )

    # --- Tabs 2-9: Detail & Audit Matrices ---
    raw_rows, hotspot_rows = build_raw_and_hotspot_rows(file_metrics, coverage_map)
    marker_rows, fixture_rows = build_pytest_rows(suite_analysis)
    mypy_rows, ruff_rows = build_diagnostic_rows(mypy_diagnostics, ruff_diagnostics)
    hygiene_rows, import_rows = build_hygiene_and_import_rows(hygiene_records, import_edges)

    return {
        "Master_Scorecard": master_rows,
        "Raw_Module_Telemetry": raw_rows,
        "CC_MI_Hotspots": hotspot_rows,
        "Test_Markers_Summary": marker_rows,
        "Conftest_Fixture_Map": fixture_rows,
        "Mypy_Diagnostics": mypy_rows,
        "Ruff_Diagnostics": ruff_rows,
        "Module_Hygiene_Audit": hygiene_rows,
        "Import_Dependency_Graph": import_rows,
    }
