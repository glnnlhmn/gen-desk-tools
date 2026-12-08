"""Path: src/gen_desk_tools/metrics/exporters/scorecard_builders.py

Master_Scorecard (Tab 1) row-matrix builders for gd_metrics telemetry.

Operational Role:
    Aggregates per-batch Radon line/complexity rollups, pytest-cov statement
    and branch coverage totals, and diagnostic/hygiene finding counts into
    the 24-column Master_Scorecard schema, including the bottom workspace
    grand-total row.

Functions:
    build_master_rows: Build the header, per-batch rows, and workspace total row.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from gen_desk_tools.metrics.collectors.coverage_collector import FileCoverageMetrics
from gen_desk_tools.metrics.collectors.hygiene_collector import ModuleHygieneRecord
from gen_desk_tools.metrics.collectors.import_collector import ImportEdgeRecord
from gen_desk_tools.metrics.collectors.mypy_collector import MypyDiagnostic
from gen_desk_tools.metrics.collectors.pytest_analyzer import PytestSuiteAnalysis
from gen_desk_tools.metrics.collectors.radon_collector import BatchRadonRollup, FileRadonMetrics
from gen_desk_tools.metrics.collectors.ruff_collector import RuffDiagnostic

__version__ = "1.0.1+build.2"

__all__ = [
    "MASTER_HEADER",
    "build_master_rows",
]

# Canonical 24-column header schema for Tab 1 (Master_Scorecard).
MASTER_HEADER: list[str] = [
    "Batch ID",
    "Tier & Scope",
    "Audit Status",
    "Files",
    "LOC",
    "LLOC",
    "SLOC",
    "Blank",
    "# Cmt",
    "Docstr",
    "(C+Doc)/SLOC %",
    "Avg CC",
    "CC C+ Count",
    "MI < A Count",
    "Stmt Cov %",
    "Branch Cov %",
    "Total Cov %",
    "Mypy Errors",
    "Ruff Errors",
    "Hygiene Flags",
    "Boundary Violations",
    "Smoke Inflation",
    "Open Findings",
    "Batch Sheet Link",
]


def _coverage_totals(
    file_metrics: Iterable[FileRadonMetrics],
    coverage_map: Mapping[str, FileCoverageMetrics],
) -> tuple[float | str, float | str, float | str]:
    """Compute statement, branch, and total coverage percentages for a file set.

    Returns ("N/A", "N/A", "N/A") when no matched files report statements, and
    "N/A" for branch coverage when a file set contains zero branches.

    Args:
        file_metrics: Iterable of Radon file telemetry records in scope.
        coverage_map: Mapping from POSIX file path to pytest-cov metrics.

    Returns:
        Three-tuple of (stmt_pct, branch_pct, total_pct) rounded to 1 decimal.
    """
    stmts = cov_lines = branches = cov_branches = 0
    for item in file_metrics:
        cov = coverage_map.get(item.file_path)
        if cov is None:
            continue
        stmts += cov.num_statements
        cov_lines += cov.covered_lines
        branches += cov.num_branches
        cov_branches += cov.covered_branches

    if stmts == 0:
        return "N/A", "N/A", "N/A"
    stmt_pct = round((cov_lines / stmts) * 100.0, 1)
    branch_pct: float | str = round((cov_branches / branches) * 100.0, 1) if branches > 0 else "N/A"
    total_pct = round(((cov_lines + cov_branches) / (stmts + branches)) * 100.0, 1)
    return stmt_pct, branch_pct, total_pct


def _sum_line_metrics(
    rollups: tuple[BatchRadonRollup, ...],
) -> tuple[int, int, int, int, int, int, int]:
    """Sum file count, LOC, LLOC, SLOC, blank, comment, and docstring counts.

    Args:
        rollups: Per-batch Radon rollup records across all scoped batches.

    Returns:
        Seven-tuple of workspace-wide line and file totals.
    """
    return (
        sum(r.file_count for r in rollups),
        sum(r.loc for r in rollups),
        sum(r.lloc for r in rollups),
        sum(r.sloc for r in rollups),
        sum(r.blank for r in rollups),
        sum(r.comments for r in rollups),
        sum(r.docstrings for r in rollups),
    )


def _sum_complexity_metrics(
    rollups: tuple[BatchRadonRollup, ...],
    total_files: int,
) -> tuple[float, int, int]:
    """Compute file-weighted average CC and total Grade C+ / MI < A counts.

    Args:
        rollups: Per-batch Radon rollup records.
        total_files: Total number of audited files across all rollups.

    Returns:
        Three-tuple of (weighted_avg_cc, cc_c_plus_count, mi_below_a_count).
    """
    weighted_sum = sum(r.avg_cc * r.file_count for r in rollups)
    avg_cc = round(weighted_sum / total_files, 2) if total_files > 0 else 0.0
    cc_c_plus = sum(r.cc_c_plus_count for r in rollups)
    mi_below_a = sum(r.mi_below_a_count for r in rollups)
    return avg_cc, cc_c_plus, mi_below_a


def _build_workspace_total_row(
    rollups: tuple[BatchRadonRollup, ...],
    file_metrics: tuple[FileRadonMetrics, ...],
    coverage_map: Mapping[str, FileCoverageMetrics],
    counts: tuple[int, int, int, int, int],
) -> list[Any]:
    """Build the bottom TOTAL / WORKSPACE rollup row for Master_Scorecard.

    Args:
        rollups: Per-batch Radon rollup records.
        file_metrics: Per-file Radon metrics across all scoped batches.
        coverage_map: Mapping from POSIX file path to pytest-cov metrics.
        counts: Five-tuple of (mypy, ruff, hygiene, boundary, smoke) totals.

    Returns:
        24-element list matching MASTER_HEADER column ordering.
    """
    total_files, total_loc, total_lloc, total_sloc, total_blank, total_cmt, total_doc = (
        _sum_line_metrics(rollups)
    )
    doc_pct = round(((total_cmt + total_doc) / total_sloc) * 100.0, 1) if total_sloc > 0 else 0.0
    avg_cc, cc_c_plus, mi_below_a = _sum_complexity_metrics(rollups, total_files)
    stmt_pct, br_pct, tot_pct = _coverage_totals(file_metrics, coverage_map)
    mypy_tot, ruff_tot, hyg_tot, bnd_tot, smoke_tot = counts
    return [
        "TOTAL / WORKSPACE",
        "All Scoped Batches",
        "-",
        total_files,
        total_loc,
        total_lloc,
        total_sloc,
        total_blank,
        total_cmt,
        total_doc,
        doc_pct,
        avg_cc,
        cc_c_plus,
        mi_below_a,
        stmt_pct,
        br_pct,
        tot_pct,
        mypy_tot,
        ruff_tot,
        hyg_tot,
        bnd_tot,
        smoke_tot,
        0,
        "",
    ]


def _format_batch_scorecard_row(
    rollup: BatchRadonRollup,
    batch_files: list[FileRadonMetrics],
    coverage_map: Mapping[str, FileCoverageMetrics],
    finding_counts: tuple[int, int, int, int, int],
) -> list[Any]:
    """Format a single batch summary row for the Master_Scorecard tab.

    Args:
        rollup: Aggregated Radon rollup for the batch.
        batch_files: Per-file Radon metrics belonging to the batch.
        coverage_map: Mapping from POSIX file path to pytest-cov metrics.
        finding_counts: Five-tuple of (mypy, ruff, hygiene, boundary, smoke) counts.

    Returns:
        24-element list matching MASTER_HEADER column ordering.
    """
    stmt_pct, br_pct, tot_pct = _coverage_totals(batch_files, coverage_map)
    mypy_c, ruff_c, hyg_c, bnd_c, smoke_c = finding_counts
    return [
        rollup.batch_id,
        f"{rollup.tier} ({rollup.scope})",
        "PENDING",
        rollup.file_count,
        rollup.loc,
        rollup.lloc,
        rollup.sloc,
        rollup.blank,
        rollup.comments,
        rollup.docstrings,
        rollup.doc_pct,
        rollup.avg_cc,
        rollup.cc_c_plus_count,
        rollup.mi_below_a_count,
        stmt_pct,
        br_pct,
        tot_pct,
        mypy_c,
        ruff_c,
        hyg_c,
        bnd_c,
        smoke_c,
        0,
        "",
    ]


def _count_batch_findings(
    suite_analysis: PytestSuiteAnalysis,
    mypy_diagnostics: tuple[MypyDiagnostic, ...],
    ruff_diagnostics: tuple[RuffDiagnostic, ...],
    hygiene_records: tuple[ModuleHygieneRecord, ...],
    import_edges: tuple[ImportEdgeRecord, ...],
) -> tuple[Counter[str], Counter[str], Counter[str], Counter[str], Counter[str]]:
    """Tally mypy, Ruff, hygiene, import boundary, and smoke inflation counts per batch.

    Args:
        suite_analysis: Parsed pytest marker and fixture analysis.
        mypy_diagnostics: Collected mypy diagnostic records.
        ruff_diagnostics: Collected Ruff lint diagnostic records.
        hygiene_records: Collected module hygiene audit records.
        import_edges: Collected import dependency graph edges.

    Returns:
        Five-tuple of Counter[str] mappings keyed by batch_id.
    """
    mypy_err = Counter(d.batch_id for d in mypy_diagnostics if d.severity == "error")
    ruff_err = Counter(r.batch_id for r in ruff_diagnostics)
    hyg_cnt = Counter(h.batch_id for h in hygiene_records if h.hygiene_flags)
    bnd_cnt = Counter(e.batch_id for e in import_edges if e.boundary_violation)
    smoke_cnt = Counter(m.batch_id for m in suite_analysis.marker_summaries if m.smoke_inflation)
    return mypy_err, ruff_err, hyg_cnt, bnd_cnt, smoke_cnt


def build_master_rows(
    rollups: tuple[BatchRadonRollup, ...],
    file_metrics: tuple[FileRadonMetrics, ...],
    coverage_map: Mapping[str, FileCoverageMetrics],
    suite_analysis: PytestSuiteAnalysis,
    mypy_diagnostics: tuple[MypyDiagnostic, ...],
    ruff_diagnostics: tuple[RuffDiagnostic, ...],
    hygiene_records: tuple[ModuleHygieneRecord, ...],
    import_edges: tuple[ImportEdgeRecord, ...],
) -> list[list[Any]]:
    """Build Master_Scorecard tab rows with per-batch rollups and workspace total.

    Args:
        rollups: Per-batch Radon rollup records.
        file_metrics: Per-file Radon telemetry records.
        coverage_map: Mapping from POSIX file path to pytest-cov metrics.
        suite_analysis: Parsed pytest marker and fixture analysis.
        mypy_diagnostics: Collected mypy diagnostic records.
        ruff_diagnostics: Collected Ruff lint diagnostic records.
        hygiene_records: Collected module hygiene audit records.
        import_edges: Collected import dependency graph edges.

    Returns:
        2D row matrix beginning with MASTER_HEADER and ending with TOTAL / WORKSPACE.
    """
    # --- Aggregate Per-Batch Diagnostic & Hygiene Counters ---
    mypy_err, ruff_err, hyg_cnt, bnd_cnt, smoke_cnt = _count_batch_findings(
        suite_analysis,
        mypy_diagnostics,
        ruff_diagnostics,
        hygiene_records,
        import_edges,
    )
    rows: list[list[Any]] = [list(MASTER_HEADER)]

    # --- Emit One Summary Row Per Active Batch ---
    for rollup in rollups:
        batch_files = [m for m in file_metrics if m.batch_id == rollup.batch_id]
        row_counts = (
            mypy_err[rollup.batch_id],
            ruff_err[rollup.batch_id],
            hyg_cnt[rollup.batch_id],
            bnd_cnt[rollup.batch_id],
            smoke_cnt[rollup.batch_id],
        )
        rows.append(_format_batch_scorecard_row(rollup, batch_files, coverage_map, row_counts))

    # --- Append Workspace Grand Total Row ---
    totals = (
        sum(mypy_err.values()),
        sum(ruff_err.values()),
        sum(hyg_cnt.values()),
        sum(bnd_cnt.values()),
        sum(smoke_cnt.values()),
    )
    rows.append(_build_workspace_total_row(rollups, file_metrics, coverage_map, totals))
    return rows
