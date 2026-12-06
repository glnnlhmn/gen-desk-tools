"""Path: src/gen_desk_tools/metrics/collectors/__init__.py

Telemetry collectors for Radon, pytest coverage, AST analysis, mypy, and Ruff.
"""

from __future__ import annotations

from gen_desk_tools.metrics.collectors.coverage_collector import (
    CoverageRunResult,
    FileCoverageMetrics,
    format_missing_lines,
    parse_coverage_json,
    run_pytest_coverage,
)
from gen_desk_tools.metrics.collectors.hygiene_collector import (
    ModuleHygieneRecord,
    collect_hygiene_metrics,
)
from gen_desk_tools.metrics.collectors.import_collector import (
    ImportEdgeRecord,
    collect_import_graph,
)
from gen_desk_tools.metrics.collectors.mypy_collector import (
    MypyDiagnostic,
    MypyRunResult,
    parse_mypy_output,
    run_mypy_check,
)
from gen_desk_tools.metrics.collectors.pytest_analyzer import (
    ConftestFixtureRecord,
    FileMarkerSummary,
    PytestSuiteAnalysis,
    analyze_pytest_suite,
)
from gen_desk_tools.metrics.collectors.radon_collector import (
    BatchRadonRollup,
    ComplexityHotspot,
    FileRadonMetrics,
    analyze_file_radon,
    collect_radon_metrics,
    discover_batch_files,
)
from gen_desk_tools.metrics.collectors.ruff_collector import (
    RuffDiagnostic,
    RuffRunResult,
    parse_ruff_json,
    run_ruff_check,
)

__version__ = "1.0.1+build.1"

__all__ = [
    "BatchRadonRollup",
    "ComplexityHotspot",
    "ConftestFixtureRecord",
    "CoverageRunResult",
    "FileCoverageMetrics",
    "FileMarkerSummary",
    "FileRadonMetrics",
    "ImportEdgeRecord",
    "ModuleHygieneRecord",
    "MypyDiagnostic",
    "MypyRunResult",
    "PytestSuiteAnalysis",
    "RuffDiagnostic",
    "RuffRunResult",
    "__version__",
    "analyze_file_radon",
    "analyze_pytest_suite",
    "collect_hygiene_metrics",
    "collect_import_graph",
    "collect_radon_metrics",
    "discover_batch_files",
    "format_missing_lines",
    "parse_coverage_json",
    "parse_mypy_output",
    "parse_ruff_json",
    "run_mypy_check",
    "run_pytest_coverage",
    "run_ruff_check",
]
