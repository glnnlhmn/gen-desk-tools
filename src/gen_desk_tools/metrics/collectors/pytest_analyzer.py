"""Path: src/gen_desk_tools/metrics/collectors/pytest_analyzer.py

AST-based pytest suite analyzer for conftest mapping, fixture reuse, and markers.

Operational Role:
    Inspects conftest.py and test_*.py files via Python AST without executing
    pytest, building a complete map of fixture scopes, reuse counts, unused or
    shadowed fixtures, marker distributions, unregistered markers, and smoke
    inflation even when collection errors exist.

Classes:
    ConftestFixtureRecord: Metadata, reuse, and shadowing telemetry for a fixture.
    FileMarkerSummary: Per-test-file marker counts and hygiene flags.
    PytestSuiteAnalysis: Aggregated fixture map and marker summary for a run.

Functions:
    analyze_pytest_suite: Execute static AST analysis across active test batches.
"""

from __future__ import annotations

import ast
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from gen_desk_tools.metrics.collectors._pytest_ast import (
    IGNORED_PARAMS,
    RawFixture,
    discover_test_and_conftest_files,
    extract_conftest_fixtures,
    extract_markers_and_usefixtures,
    iter_test_functions,
    parse_ast_safe,
)
from gen_desk_tools.metrics.config import BatchDefinition
from gen_desk_tools.metrics.progress import ProgressReporter

__version__ = "1.0.1+build.2"

__all__ = [
    "BUILTIN_PYTEST_MARKERS",
    "ConftestFixtureRecord",
    "DEFAULT_REGISTERED_MARKERS",
    "FileMarkerSummary",
    "PytestSuiteAnalysis",
    "SMOKE_PER_FILE_LIMIT",
    "analyze_pytest_suite",
]

# Standard 5-marker taxonomy and built-in pytest markers excluded from custom checks.
DEFAULT_REGISTERED_MARKERS = frozenset({"unit", "regression", "integration", "integrity", "smoke"})
BUILTIN_PYTEST_MARKERS = frozenset({"parametrize", "skip", "skipif", "xfail", "filterwarnings"})
SMOKE_PER_FILE_LIMIT = 2


@dataclass(frozen=True)
class ConftestFixtureRecord:
    """Metadata and reuse telemetry for a single fixture in a conftest.py."""

    conftest_path: str
    scope_dir: str
    name: str
    lineno: int
    fixture_scope: str
    autouse: bool
    parameterized: bool
    reuse_count: int
    consumer_file_count: int
    is_unused: bool
    is_shadowed: bool
    shadowed_by: tuple[str, ...] = ()


@dataclass(frozen=True)
class FileMarkerSummary:
    """Per-test-file marker distribution and hygiene flags."""

    batch_id: str
    file_path: str
    test_count: int
    unmarked_count: int
    unit_count: int
    regression_count: int
    integration_count: int
    integrity_count: int
    smoke_count: int
    unregistered_markers: tuple[str, ...]
    smoke_inflation: bool
    parse_error: str


@dataclass(frozen=True)
class PytestSuiteAnalysis:
    """Aggregated conftest fixture map and marker hygiene summary."""

    fixtures: tuple[ConftestFixtureRecord, ...]
    marker_summaries: tuple[FileMarkerSummary, ...]
    total_test_files: int
    total_test_functions: int
    total_unmarked_tests: int
    total_unused_fixtures: int


def _record_fixture_usage(
    fix_name: str,
    consumer_path: str,
    reuse_counts: Counter[str],
    consumer_files: dict[str, set[str]],
) -> None:
    """Increment reuse count and record consumer file for fix_name."""
    reuse_counts[fix_name] += 1
    consumer_files.setdefault(fix_name, set()).add(consumer_path)


def _tally_test_functions(
    test_funcs: list[tuple[ast.FunctionDef | ast.AsyncFunctionDef, list[ast.expr]]],
    rel_path: str,
    valid_markers: set[str],
    reuse_counts: Counter[str],
    consumer_files: dict[str, set[str]],
) -> tuple[Counter[str], int, tuple[str, ...]]:
    """Tally marker frequencies, unmarked count, unregistered markers, and fixture uses."""
    file_counts: Counter[str] = Counter()
    unmarked = 0
    unregistered: set[str] = set()

    for func_node, decorators in test_funcs:
        markers, use_fix = extract_markers_and_usefixtures(decorators)
        custom_markers = [m for m in markers if m not in BUILTIN_PYTEST_MARKERS]
        if not custom_markers:
            unmarked += 1
        else:
            file_counts.update(custom_markers)
            unregistered.update(m for m in custom_markers if m not in valid_markers)

        arg_names = [a.arg for a in func_node.args.args if a.arg not in IGNORED_PARAMS]
        for fix_name in (*arg_names, *use_fix):
            _record_fixture_usage(fix_name, rel_path, reuse_counts, consumer_files)

    return file_counts, unmarked, tuple(sorted(unregistered))


def _analyze_single_test_file(
    batch_id: str,
    test_path: Path,
    workspace_root: Path,
    valid_markers: set[str],
    reuse_counts: Counter[str],
    consumer_files: dict[str, set[str]],
) -> tuple[FileMarkerSummary, int, int]:
    """Analyze one test file and return (summary, test_count, unmarked_count)."""
    rel_path = test_path.relative_to(workspace_root).as_posix()
    tree, parse_err = parse_ast_safe(test_path)
    if tree is None:
        return (
            FileMarkerSummary(
                batch_id=batch_id,
                file_path=rel_path,
                test_count=0,
                unmarked_count=0,
                unit_count=0,
                regression_count=0,
                integration_count=0,
                integrity_count=0,
                smoke_count=0,
                unregistered_markers=(),
                smoke_inflation=False,
                parse_error=parse_err,
            ),
            0,
            0,
        )

    test_funcs = iter_test_functions(tree)
    file_counts, unmarked, unregistered = _tally_test_functions(
        test_funcs,
        rel_path,
        valid_markers,
        reuse_counts,
        consumer_files,
    )
    smoke_count = file_counts["smoke"]
    summary = FileMarkerSummary(
        batch_id=batch_id,
        file_path=rel_path,
        test_count=len(test_funcs),
        unmarked_count=unmarked,
        unit_count=file_counts["unit"],
        regression_count=file_counts["regression"],
        integration_count=file_counts["integration"],
        integrity_count=file_counts["integrity"],
        smoke_count=smoke_count,
        unregistered_markers=unregistered,
        smoke_inflation=smoke_count > SMOKE_PER_FILE_LIMIT,
        parse_error="",
    )
    return summary, len(test_funcs), unmarked


def _finalize_fixture_records(
    raw_fixtures: list[RawFixture],
    reuse_counts: Counter[str],
    consumer_files: dict[str, set[str]],
) -> tuple[ConftestFixtureRecord, ...]:
    """Build finalized ConftestFixtureRecord tuples with reuse and shadowing flags."""
    name_occurrences = Counter(f.name for f in raw_fixtures)
    paths_by_name: dict[str, set[str]] = {}
    for raw_fix in raw_fixtures:
        paths_by_name.setdefault(raw_fix.name, set()).add(raw_fix.conftest_path)

    fixture_records: list[ConftestFixtureRecord] = []
    for raw_fix in raw_fixtures:
        uses = reuse_counts[raw_fix.name]
        consumers = len(consumer_files.get(raw_fix.name, set()))
        conflicts = tuple(
            sorted(p for p in paths_by_name[raw_fix.name] if p != raw_fix.conftest_path)
        )
        fixture_records.append(
            ConftestFixtureRecord(
                conftest_path=raw_fix.conftest_path,
                scope_dir=raw_fix.scope_dir,
                name=raw_fix.name,
                lineno=raw_fix.lineno,
                fixture_scope=raw_fix.fixture_scope,
                autouse=raw_fix.autouse,
                parameterized=raw_fix.parameterized,
                reuse_count=uses,
                consumer_file_count=consumers,
                is_unused=(uses == 0 and not raw_fix.autouse),
                is_shadowed=name_occurrences[raw_fix.name] > 1,
                shadowed_by=conflicts,
            )
        )

    return tuple(fixture_records)


def analyze_pytest_suite(
    workspace_root: Path,
    batches: tuple[BatchDefinition, ...],
    *,
    registered_markers: tuple[str, ...] = (),
    progress: ProgressReporter | None = None,
) -> PytestSuiteAnalysis:
    """Analyze conftest.py fixture hierarchies, reuse counts, and marker hygiene.

    Args:
        workspace_root: Resolved root directory of the repository.
        batches: Scoped batch definitions specifying test paths to analyze.
        registered_markers: Allowed marker names from pyproject.toml; defaults
            to DEFAULT_REGISTERED_MARKERS when empty.
        progress: Optional reporter receiving per-file AST progress updates.
    """
    # --- Phase 1: Discover Files & Index Conftest Fixtures ---
    valid_markers = (
        set(registered_markers) if registered_markers else set(DEFAULT_REGISTERED_MARKERS)
    )
    test_files, conftest_files = discover_test_and_conftest_files(workspace_root, batches)

    raw_fixtures: list[RawFixture] = []
    for cf_path in conftest_files:
        raw_fixtures.extend(extract_conftest_fixtures(cf_path, workspace_root))

    reuse_counts: Counter[str] = Counter()
    consumer_files: dict[str, set[str]] = {}

    # Count fixture-to-fixture dependencies before scanning test modules.
    for raw_fix in raw_fixtures:
        for dep in raw_fix.depends_on:
            _record_fixture_usage(dep, raw_fix.conftest_path, reuse_counts, consumer_files)

    # --- Phase 2: Analyze Test Modules for Markers & Fixture Usage ---
    marker_summaries: list[FileMarkerSummary] = []
    total_tests = 0
    total_unmarked = 0
    total_files = len(test_files)

    for idx, (batch_id, test_path) in enumerate(test_files, start=1):
        summary, fn_count, unmarked_count = _analyze_single_test_file(
            batch_id,
            test_path,
            workspace_root,
            valid_markers,
            reuse_counts,
            consumer_files,
        )
        marker_summaries.append(summary)
        total_tests += fn_count
        total_unmarked += unmarked_count
        if progress is not None:
            progress.update("Pytest AST analysis", current=idx, total=total_files)

    # --- Phase 3: Compute Shadowing & Finalize Suite Analysis ---
    fixture_records = _finalize_fixture_records(raw_fixtures, reuse_counts, consumer_files)
    unused_total = sum(1 for f in fixture_records if f.is_unused)
    return PytestSuiteAnalysis(
        fixtures=fixture_records,
        marker_summaries=tuple(marker_summaries),
        total_test_files=len(marker_summaries),
        total_test_functions=total_tests,
        total_unmarked_tests=total_unmarked,
        total_unused_fixtures=unused_total,
    )
