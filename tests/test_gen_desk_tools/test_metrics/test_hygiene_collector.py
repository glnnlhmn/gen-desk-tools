"""Path: tests/test_gen_desk_tools/test_metrics/test_hygiene_collector.py

Unit, regression, integration, and invariant tests for hygiene_collector.

Operational Role:
    Verifies AST-based module hygiene checks (Path header, PEP 440 version,
    __all__, future annotations, README.md listing, test parity), __init__,
    __main__, and private helper exemptions, flattened parent and consolidated
    package test parity, GAP-10 resilience to SyntaxError, OSError, and
    non-UTF-8 files, 4-tier logging emission, and ModuleHygieneRecord immutability.
"""

from __future__ import annotations

import dataclasses
import io
import logging
from pathlib import Path

import pytest

from gen_desk_tools.metrics.collectors import hygiene_collector as hygiene_mod
from gen_desk_tools.metrics.collectors.hygiene_collector import (
    ModuleHygieneRecord,
    collect_hygiene_metrics,
)
from gen_desk_tools.metrics.config import BatchDefinition
from gen_desk_tools.metrics.progress import ProgressReporter

__version__ = "1.0.1+build.2"

_HYGIENE_LOGGER = "gen_desk_tools.metrics.collectors.hygiene_collector"


# ==========================================================================
# GROUP 1: Smoke & Primary Entrypoints
# Note: End-to-end compliant module scan, exemptions, and ProgressReporter.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.integration
def test_collect_hygiene_metrics_passes_compliant_module_and_init(tmp_path: Path) -> None:
    """Verify compliant modules, prefixed test files, and __init__.py pass cleanly."""
    pkg = tmp_path / "src" / "gda" / "core"
    pkg.mkdir(parents=True)
    (pkg / "README.md").write_text("# Core\n- alpha.py\n- beta.py\n", encoding="utf-8")
    (pkg / "alpha.py").write_text(
        '"""Path: src/gda/core/alpha.py\n\nAlpha module.\n"""\n'
        "from __future__ import annotations\n"
        '__version__ = "1.0.0+build.1"\n'
        '__all__ = ["X"]\n'
        "X, Y = 1, 2\n",
        encoding="utf-8",
    )
    (pkg / "beta.py").write_text(
        '"""Path: src/gda/core/beta.py\n\nBeta module.\n"""\n'
        "from __future__ import annotations\n"
        '__version__ = "1.0.0+build.1"\n',
        encoding="utf-8",
    )
    (pkg / "__init__.py").write_text(
        '"""Path: src/gda/core/__init__.py\n\nInit.\n"""\n'
        "from __future__ import annotations\n"
        '__version__ = "1.0.0+build.1"\n',
        encoding="utf-8",
    )
    test_dir = tmp_path / "tests" / "test_gda" / "test_core"
    test_dir.mkdir(parents=True)
    (test_dir / "test_core_alpha.py").write_text("def test_ok(): pass\n", encoding="utf-8")

    batches = (BatchDefinition("B1", "gda", "T0", ("src/gda/core",), ()),)
    buf = io.StringIO()
    reporter = ProgressReporter(total_stages=1, stream=buf)

    records = collect_hygiene_metrics(tmp_path, batches, progress=reporter)
    by_path = {r.file_path: r for r in records}

    assert by_path["src/gda/core/alpha.py"].hygiene_flags == ()
    assert by_path["src/gda/core/alpha.py"].has_all is True
    assert by_path["src/gda/core/beta.py"].hygiene_flags == ("MISSING_TEST_FILE",)
    assert by_path["src/gda/core/__init__.py"].hygiene_flags == ()
    assert "Module hygiene audit: 3/3 (100%)" in buf.getvalue()


# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: Public interface exports, __main__.py exemptions, and test-file matching.
# ==========================================================================


@pytest.mark.unit
def test_hygiene_collector_exposes_expected_public_interface() -> None:
    """Verify hygiene_collector exports its expected public symbols."""
    expected = {
        "ModuleHygieneRecord",
        "collect_hygiene_metrics",
    }
    assert expected.issubset(set(hygiene_mod.__all__))


@pytest.mark.integration
def test_collect_hygiene_metrics_exempts_main_module_from_readme_and_tests(
    tmp_path: Path,
) -> None:
    """Verify __main__.py is exempt from README listing and test file parity."""
    pkg = tmp_path / "src" / "gda" / "cli"
    pkg.mkdir(parents=True)
    (pkg / "__main__.py").write_text(
        '"""Path: src/gda/cli/__main__.py\n\nEntrypoint.\n"""\n'
        "from __future__ import annotations\n"
        '__version__ = "1.0.0+build.1"\n',
        encoding="utf-8",
    )
    batches = (BatchDefinition("B1", "cli", "T1", ("src/gda/cli",), ()),)

    records = collect_hygiene_metrics(tmp_path, batches, progress=None)

    assert len(records) == 1
    assert records[0].readme_listed is True
    assert records[0].test_file_exists is True
    assert records[0].hygiene_flags == ()


@pytest.mark.regression
@pytest.mark.integration
def test_collect_hygiene_metrics_matches_suffixed_domain_test_files(
    tmp_path: Path,
) -> None:
    """Verify AUD-B1-004: test_<stem>_<suffix>.py (e.g. test_archival_enums.py) satisfies parity."""
    pkg = tmp_path / "src" / "gda" / "core" / "enums"
    pkg.mkdir(parents=True)
    (pkg / "README.md").write_text("# Enums\n- archival.py\n- orphan.py\n", encoding="utf-8")
    (pkg / "archival.py").write_text(
        '"""Path: src/gda/core/enums/archival.py\n\nArchival enums.\n"""\n'
        "from __future__ import annotations\n"
        '__version__ = "1.0.0+build.1"\n',
        encoding="utf-8",
    )
    (pkg / "orphan.py").write_text(
        '"""Path: src/gda/core/enums/orphan.py\n\nOrphan enums.\n"""\n'
        "from __future__ import annotations\n"
        '__version__ = "1.0.0+build.1"\n',
        encoding="utf-8",
    )

    test_dir = tmp_path / "tests" / "test_gda" / "test_core" / "test_enums"
    test_dir.mkdir(parents=True)
    (test_dir / "test_archival_enums.py").write_text("def test_ok(): pass\n", encoding="utf-8")

    batches = (BatchDefinition("B1", "gda", "T0", ("src/gda/core/enums",), ()),)
    records = collect_hygiene_metrics(tmp_path, batches, progress=None)
    by_path = {r.file_path: r for r in records}

    assert by_path["src/gda/core/enums/archival.py"].test_file_exists is True
    assert by_path["src/gda/core/enums/archival.py"].hygiene_flags == ()
    assert by_path["src/gda/core/enums/orphan.py"].test_file_exists is False
    assert by_path["src/gda/core/enums/orphan.py"].hygiene_flags == ("MISSING_TEST_FILE",)


@pytest.mark.regression
@pytest.mark.integration
def test_collect_hygiene_metrics_matches_flattened_parent_consolidated_and_private_helpers(
    tmp_path: Path,
) -> None:
    """Verify flattened parent test dirs, consolidated exporters suite, and _*.py helpers pass."""
    collectors_dir = tmp_path / "src" / "gen_desk_tools" / "metrics" / "collectors"
    exporters_dir = tmp_path / "src" / "gen_desk_tools" / "metrics" / "exporters"
    collectors_dir.mkdir(parents=True)
    exporters_dir.mkdir(parents=True)

    (collectors_dir / "README.md").write_text(
        "# Collectors\n- coverage_collector.py\n- _pytest_ast.py\n", encoding="utf-8"
    )
    (collectors_dir / "coverage_collector.py").write_text(
        '"""Path: src/gen_desk_tools/metrics/collectors/coverage_collector.py\n\nCov.\n"""\n'
        "from __future__ import annotations\n"
        '__version__ = "1.0.1+build.1"\n',
        encoding="utf-8",
    )
    (collectors_dir / "_pytest_ast.py").write_text(
        '"""Path: src/gen_desk_tools/metrics/collectors/_pytest_ast.py\n\nAST helper.\n"""\n'
        "from __future__ import annotations\n"
        '__version__ = "1.0.1+build.1"\n',
        encoding="utf-8",
    )
    (exporters_dir / "README.md").write_text(
        "# Exporters\n- detail_builders.py\n", encoding="utf-8"
    )
    (exporters_dir / "detail_builders.py").write_text(
        '"""Path: src/gen_desk_tools/metrics/exporters/detail_builders.py\n\nBuilders.\n"""\n'
        "from __future__ import annotations\n"
        '__version__ = "1.0.1+build.1"\n',
        encoding="utf-8",
    )

    test_metrics = tmp_path / "tests" / "test_gen_desk_tools" / "test_metrics"
    test_metrics.mkdir(parents=True)
    (test_metrics / "test_coverage_collector.py").write_text(
        "def test_ok(): pass\n", encoding="utf-8"
    )
    (test_metrics / "test_exporters.py").write_text("def test_ok(): pass\n", encoding="utf-8")

    batches = (BatchDefinition("GDT", "gd_tools", "Tools", ("src/gen_desk_tools/metrics",), ()),)
    records = collect_hygiene_metrics(tmp_path, batches, progress=None)
    by_path = {r.file_path: r for r in records}

    assert (
        by_path["src/gen_desk_tools/metrics/collectors/coverage_collector.py"].hygiene_flags == ()
    )
    assert by_path["src/gen_desk_tools/metrics/collectors/_pytest_ast.py"].hygiene_flags == ()
    assert by_path["src/gen_desk_tools/metrics/exporters/detail_builders.py"].hygiene_flags == ()


# ==========================================================================
# GROUP 3: Edge Cases & Boundary Conditions
# Note: Empty batch tuples return empty records without error.
# ==========================================================================


@pytest.mark.regression
def test_collect_hygiene_metrics_empty_batches_returns_empty_tuple(tmp_path: Path) -> None:
    """Verify collect_hygiene_metrics returns an empty tuple when given no batches."""
    assert collect_hygiene_metrics(tmp_path, ()) == ()


# ==========================================================================
# GROUP 4: Error Handling & Validation Failures
# Note: Missing metadata flags and GAP-10 resilience (SyntaxError / non-UTF-8 / OSError).
# ==========================================================================


@pytest.mark.regression
def test_collect_hygiene_metrics_flags_missing_metadata_and_syntax_error(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify hygiene violations and SyntaxError files are flagged without crashing."""
    loose = tmp_path / "scripts"
    loose.mkdir(parents=True)
    (loose / "bad_meta.py").write_text("x = 1\n", encoding="utf-8")
    (loose / "broken.py").write_text("def oops(:\n", encoding="utf-8")
    batches = (BatchDefinition("B2", "system", "Sys", ("scripts",), ()),)

    with caplog.at_level(logging.ERROR, logger=_HYGIENE_LOGGER):
        records = collect_hygiene_metrics(tmp_path, batches, progress=None)

    by_path = {r.file_path: r for r in records}
    assert "MISSING_PATH_HEADER" in by_path["scripts/bad_meta.py"].hygiene_flags
    assert "INVALID_VERSION" in by_path["scripts/bad_meta.py"].hygiene_flags
    assert "NO_FUTURE_ANNOTATIONS" in by_path["scripts/bad_meta.py"].hygiene_flags
    assert "NOT_IN_README" in by_path["scripts/bad_meta.py"].hygiene_flags
    assert "MISSING_TEST_FILE" in by_path["scripts/bad_meta.py"].hygiene_flags
    assert by_path["scripts/broken.py"].hygiene_flags == ("SYNTAX_ERROR",)
    assert any(r.levelname == "ERROR" and "broken.py" in r.message for r in caplog.records)


@pytest.mark.regression
@pytest.mark.integration
def test_collect_hygiene_metrics_handles_non_utf8_file_without_crashing(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify GAP-10: non-UTF-8 bytes log ERROR, flag the file, and audit remaining files."""
    pkg = tmp_path / "src" / "gda" / "core"
    pkg.mkdir(parents=True)
    (pkg / "good.py").write_text(
        '"""Path: src/gda/core/good.py\n\nGood.\n"""\n'
        "from __future__ import annotations\n"
        '__version__ = "1.0.0+build.1"\n',
        encoding="utf-8",
    )
    (pkg / "corrupt.py").write_bytes(b"\xff\xfe\x00\x01")
    batches = (BatchDefinition("B1", "gda", "T0", ("src/gda/core",), ()),)

    with caplog.at_level(logging.ERROR, logger=_HYGIENE_LOGGER):
        records = collect_hygiene_metrics(tmp_path, batches, progress=None)

    by_path = {r.file_path: r for r in records}
    assert "src/gda/core/good.py" in by_path
    assert "ENCODING_ERROR" in by_path["src/gda/core/corrupt.py"].hygiene_flags
    assert any(r.levelname == "ERROR" and "corrupt.py" in r.message for r in caplog.records)


@pytest.mark.regression
@pytest.mark.integration
def test_collect_hygiene_metrics_handles_os_error_without_crashing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify OSError during file read logs ERROR, flags READ_ERROR, and continues."""
    pkg = tmp_path / "src" / "gda" / "core"
    pkg.mkdir(parents=True)
    (pkg / "good.py").write_text("x = 1\n", encoding="utf-8")
    locked = pkg / "locked.py"
    locked.write_text("x = 2\n", encoding="utf-8")
    batches = (BatchDefinition("B1", "gda", "T0", ("src/gda/core",), ()),)

    original_read_text = Path.read_text

    def _guarded_read_text(self: Path, *args: object, **kwargs: object) -> str:
        if self == locked:
            raise PermissionError("access denied")
        return original_read_text(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Path, "read_text", _guarded_read_text)

    with caplog.at_level(logging.ERROR, logger=_HYGIENE_LOGGER):
        records = collect_hygiene_metrics(tmp_path, batches, progress=None)

    by_path = {r.file_path: r for r in records}
    assert "src/gda/core/good.py" in by_path
    assert by_path["src/gda/core/locked.py"].hygiene_flags == ("READ_ERROR",)
    assert any(r.levelname == "ERROR" and "locked.py" in r.message for r in caplog.records)


# ==========================================================================
# GROUP 5: Filesystem, CLI & Integration
# Note: 4-tier logging emission (INFO, VERBOSE, DEBUG) via caplog.
# ==========================================================================


@pytest.mark.integration
def test_collect_hygiene_metrics_emits_info_verbose_and_debug_log_records(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify collect_hygiene_metrics emits INFO, VERBOSE, and DEBUG log records."""
    pkg = tmp_path / "src" / "gda" / "core"
    pkg.mkdir(parents=True)
    (pkg / "mod.py").write_text("x = 1\n", encoding="utf-8")
    batches = (BatchDefinition("B1", "gda", "T0", ("src/gda/core",), ()),)

    with caplog.at_level(logging.DEBUG, logger=_HYGIENE_LOGGER):
        collect_hygiene_metrics(tmp_path, batches, progress=None)

    levels = {record.levelname for record in caplog.records}
    assert {"INFO", "VERBOSE", "DEBUG"}.issubset(levels)


# ==========================================================================
# GROUP 6: Integrity & Invariants
# Note: Frozen dataclass immutability for ModuleHygieneRecord.
# ==========================================================================


@pytest.mark.integrity
def test_module_hygiene_record_is_immutable() -> None:
    """Verify ModuleHygieneRecord rejects in-place attribute mutation."""
    rec = ModuleHygieneRecord(
        "B1", "src/gda/core/a.py", True, "1.0.0+build.1", True, True, True, True, True, ()
    )

    with pytest.raises(dataclasses.FrozenInstanceError):
        rec.pep440_valid = False  # type: ignore[misc]


@pytest.mark.regression
@pytest.mark.integration
def test_collect_hygiene_metrics_matches_consolidated_migrations_test_file(
    tmp_path: Path,
) -> None:
    """Verify modules under migrations/ match a consolidated parent test_migrations.py."""
    mig_dir = tmp_path / "src" / "gda" / "db" / "schema" / "migrations"
    mig_dir.mkdir(parents=True)
    (mig_dir / "README.md").write_text("# Migrations\n- v001_init.py\n", encoding="utf-8")
    (mig_dir / "v001_init.py").write_text(
        '"""Path: src/gda/db/schema/migrations/v001_init.py\n\nInitial migration.\n"""\n'
        "from __future__ import annotations\n"
        '__version__ = "1.0.0+build.1"\n',
        encoding="utf-8",
    )
    test_parent = tmp_path / "tests" / "test_gda" / "test_db" / "test_schema"
    test_parent.mkdir(parents=True)
    (test_parent / "test_migrations.py").write_text("def test_v001(): pass\n", encoding="utf-8")

    batches = (BatchDefinition("B1", "gda", "T0", ("src/gda/db/schema/migrations",), ()),)
    records = collect_hygiene_metrics(tmp_path, batches, progress=None)

    assert len(records) == 1
    assert records[0].test_file_exists is True
    assert records[0].hygiene_flags == ()
