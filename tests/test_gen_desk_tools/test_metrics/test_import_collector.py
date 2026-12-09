"""Path: tests/test_gen_desk_tools/test_metrics/test_import_collector.py

Unit, regression, integration, and invariant tests for import_collector.
"""

from __future__ import annotations

import dataclasses
import io
import logging
from pathlib import Path

import pytest

from gen_desk_tools.metrics.collectors import import_collector as import_mod
from gen_desk_tools.metrics.collectors.import_collector import (
    ImportEdgeRecord,
    collect_import_graph,
)
from gen_desk_tools.metrics.config import BatchDefinition
from gen_desk_tools.metrics.progress import ProgressReporter

__version__ = "1.1.0+build.1"

_IMPORT_LOGGER = "gen_desk_tools.metrics.collectors.import_collector"


# ==========================================================================
# GROUP 1: Smoke & Primary Entrypoints
# Note: End-to-end boundary detection, stdlib filtering, and progress updates.
# ==========================================================================


@pytest.mark.smoke
@pytest.mark.integration
def test_collect_import_graph_detects_boundary_violations_and_filters_stdlib(
    tmp_path: Path,
    progress_buffer: tuple[io.StringIO, ProgressReporter],
) -> None:
    """Verify stdlib imports are omitted while third-party and boundary violations stay."""
    core_dir = tmp_path / "src" / "gda" / "core"
    core_dir.mkdir(parents=True)
    (core_dir / "errors.py").write_text(
        "import json\n"
        "import pydantic\n"
        "from gda.core import config\n"
        "from gda.io import backup\n"
        "from . import local_only\n",
        encoding="utf-8",
    )
    (core_dir / "broken.py").write_text("def bad(:\n", encoding="utf-8")
    batches = (BatchDefinition("B1", "gda", "T0", ("src/gda/core",), ()),)
    buf, reporter = progress_buffer

    edges = collect_import_graph(tmp_path, batches, progress=reporter)
    by_target = {e.imported_module: e for e in edges}

    assert "json" not in by_target
    assert by_target["pydantic"].target_layer == "third_party"
    assert by_target["pydantic"].boundary_violation is False
    assert by_target["gda.core"].boundary_violation is False
    assert by_target["gda.io"].boundary_violation is True
    assert "gda.core cannot import gda.io" in by_target["gda.io"].violation_reason
    assert "Import dependency graph: 2/2 (100%)" in buf.getvalue()


# ==========================================================================
# GROUP 2: Core Logic & Happy Paths
# Note: Public interface exports, GDA and GenDesk Tools layer allowlists.
# ==========================================================================


@pytest.mark.unit
def test_import_collector_exposes_expected_public_interface() -> None:
    """Verify import_collector exports its expected public symbols."""
    assert {"ImportEdgeRecord", "collect_import_graph"}.issubset(set(import_mod.__all__))


@pytest.mark.unit
def test_collect_import_graph_handles_non_gda_layers_without_progress(tmp_path: Path) -> None:
    """Verify system modules importing gda are not flagged as boundary violations."""
    sys_dir = tmp_path / "src" / "system"
    sys_dir.mkdir(parents=True)
    (sys_dir / "__init__.py").write_text("import gda.core\n", encoding="utf-8")
    batches = (BatchDefinition("Group-S", "system", "Sys", ("src/system",), ()),)

    edges = collect_import_graph(tmp_path, batches, progress=None)

    assert len(edges) == 1
    assert edges[0].source_module == "system"
    assert edges[0].source_layer == "system"
    assert edges[0].boundary_violation is False


@pytest.mark.unit
def test_collect_import_graph_enforces_gda_io_layer_allowlist(tmp_path: Path) -> None:
    """Verify gda.io may import gda.core but is flagged when importing gda.model."""
    io_dir = tmp_path / "src" / "gda" / "io"
    io_dir.mkdir(parents=True)
    (io_dir / "writer.py").write_text(
        "from gda.core import config\nfrom gda.model import person\n",
        encoding="utf-8",
    )
    batches = (BatchDefinition("B2", "gda", "T1", ("src/gda/io",), ()),)

    edges = collect_import_graph(tmp_path, batches, progress=None)
    by_target = {e.imported_module: e for e in edges}

    assert by_target["gda.core"].boundary_violation is False
    assert by_target["gda.model"].boundary_violation is True
    assert "gda.io cannot import gda.model" in by_target["gda.model"].violation_reason


@pytest.mark.unit
def test_collect_import_graph_enforces_gen_desk_tools_internal_layers(
    metrics_workspace: Path,
) -> None:
    """Verify DEC-04: gen_desk_tools enforces core -> tools -> menu unidirectional rules."""
    gdt = metrics_workspace / "src" / "gen_desk_tools"
    (gdt / "core").mkdir(parents=True)
    (gdt / "metrics").mkdir(parents=True)

    (gdt / "core" / "bad_core.py").write_text(
        "from gen_desk_tools.metrics import config\n",
        encoding="utf-8",
    )
    (gdt / "metrics" / "tool_mod.py").write_text(
        "from gen_desk_tools.core import workspace\nfrom gen_desk_tools import menu\n",
        encoding="utf-8",
    )
    (gdt / "menu.py").write_text(
        "from gen_desk_tools.core import cli\nfrom gen_desk_tools.metrics import cli as mcli\n",
        encoding="utf-8",
    )
    (gdt / "__main__.py").write_text(
        "from gen_desk_tools.menu import main\n",
        encoding="utf-8",
    )
    batches = (BatchDefinition("GDT", "gd_tools", "Tools", ("src/gen_desk_tools",), ()),)

    edges = collect_import_graph(metrics_workspace, batches, progress=None)
    by_pair = {(e.source_module, e.imported_module): e for e in edges}

    core_to_tools = by_pair[("gen_desk_tools.core.bad_core", "gen_desk_tools.metrics")]
    assert core_to_tools.source_layer == "gen_desk_tools.core"
    assert core_to_tools.target_layer == "gen_desk_tools.tools"
    assert core_to_tools.boundary_violation is True
    assert (
        "gen_desk_tools.core cannot import gen_desk_tools.tools" in core_to_tools.violation_reason
    )

    tools_to_core = by_pair[("gen_desk_tools.metrics.tool_mod", "gen_desk_tools.core")]
    assert tools_to_core.boundary_violation is False

    menu_to_core = by_pair[("gen_desk_tools.menu", "gen_desk_tools.core")]
    menu_to_tools = by_pair[("gen_desk_tools.menu", "gen_desk_tools.metrics")]
    assert menu_to_core.source_layer == "gen_desk_tools.menu"
    assert menu_to_core.boundary_violation is False
    assert menu_to_tools.boundary_violation is False

    main_to_menu = by_pair[("gen_desk_tools.__main__", "gen_desk_tools.menu")]
    assert main_to_menu.source_layer == "gen_desk_tools.menu"
    assert main_to_menu.boundary_violation is False


# ==========================================================================
# GROUP 3: Edge Cases & Boundary Conditions
# Note: Empty batches, unresolvable relative imports, and RARE-06 dynamic/star.
# ==========================================================================


@pytest.mark.regression
def test_collect_import_graph_empty_batches_returns_empty_tuple(tmp_path: Path) -> None:
    """Verify collect_import_graph returns an empty tuple when given no batches."""
    assert collect_import_graph(tmp_path, ()) == ()


@pytest.mark.regression
def test_collect_import_graph_ignores_unresolvable_top_level_relative_import(
    tmp_path: Path,
) -> None:
    """Verify a bare relative import in a top-level non-package module is skipped cleanly."""
    src_dir = tmp_path / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "standalone.py").write_text("from . import sibling\n", encoding="utf-8")
    batches = (BatchDefinition("Top", "src", "T0", ("src/standalone.py",), ()),)

    assert collect_import_graph(tmp_path, batches, progress=None) == ()


@pytest.mark.regression
@pytest.mark.integration
def test_collect_import_graph_detects_dynamic_star_and_relative_imports(
    tmp_path: Path,
) -> None:
    """Verify RARE-06: dynamic, star, and multi-level relative imports resolve layers."""
    sub_dir = tmp_path / "src" / "gda" / "core" / "sub"
    sub_dir.mkdir(parents=True)
    (sub_dir / "tricky.py").write_text(
        "import importlib\n"
        "from gda.enums import *\n"
        "from ...io import backup\n"
        "from .....external_pkg import thing\n"
        'mod = importlib.import_module("gda.model.person")\n'
        'dyn_name = "gda.model.event"\n'
        "importlib.import_module(dyn_name)\n"
        'print("ok")\n',
        encoding="utf-8",
    )
    batches = (BatchDefinition("B1", "gda", "T0", ("src/gda/core",), ()),)

    edges = collect_import_graph(tmp_path, batches, progress=None)
    by_target = {e.imported_module: e for e in edges}

    assert by_target["gda.enums"].boundary_violation is True
    assert by_target["gda.io"].boundary_violation is True
    assert by_target["gda.model.person"].boundary_violation is True
    assert by_target["external_pkg"].target_layer == "third_party"


# ==========================================================================
# GROUP 4: Error Handling & Validation Failures
# Note: GAP-10 resilience to SyntaxError and non-UTF-8 source files.
# ==========================================================================


@pytest.mark.regression
@pytest.mark.integration
def test_collect_import_graph_skips_syntax_error_and_logs_error(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify GAP-10: SyntaxError logs ERROR and analyzes remaining valid files."""
    core_dir = tmp_path / "src" / "gda" / "core"
    core_dir.mkdir(parents=True)
    (core_dir / "good.py").write_text("import pydantic\n", encoding="utf-8")
    (core_dir / "broken.py").write_text("def oops(:\n", encoding="utf-8")
    batches = (BatchDefinition("B1", "gda", "T0", ("src/gda/core",), ()),)

    with caplog.at_level(logging.ERROR, logger=_IMPORT_LOGGER):
        edges = collect_import_graph(tmp_path, batches, progress=None)

    assert [e.imported_module for e in edges] == ["pydantic"]
    assert any(r.levelname == "ERROR" and "broken.py" in r.message for r in caplog.records)


@pytest.mark.regression
@pytest.mark.integration
def test_collect_import_graph_skips_non_utf8_file_and_logs_error(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify GAP-10: non-UTF-8 bytes log ERROR and analyze remaining valid files."""
    core_dir = tmp_path / "src" / "gda" / "core"
    core_dir.mkdir(parents=True)
    (core_dir / "good.py").write_text("import pydantic\n", encoding="utf-8")
    (core_dir / "corrupt.py").write_bytes(b"\xff\xfe\x00\x01")
    batches = (BatchDefinition("B1", "gda", "T0", ("src/gda/core",), ()),)

    with caplog.at_level(logging.ERROR, logger=_IMPORT_LOGGER):
        edges = collect_import_graph(tmp_path, batches, progress=None)

    assert [e.imported_module for e in edges] == ["pydantic"]
    assert any(r.levelname == "ERROR" and "corrupt.py" in r.message for r in caplog.records)


# ==========================================================================
# GROUP 5: Filesystem, CLI & Integration
# Note: 4-tier logging emission (INFO, VERBOSE, DEBUG) via caplog.
# ==========================================================================


@pytest.mark.integration
def test_collect_import_graph_emits_info_verbose_and_debug_log_records(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify collect_import_graph emits INFO, VERBOSE, and DEBUG log records."""
    core_dir = tmp_path / "src" / "gda" / "core"
    core_dir.mkdir(parents=True)
    (core_dir / "mod.py").write_text("import pydantic\n", encoding="utf-8")
    batches = (BatchDefinition("B1", "gda", "T0", ("src/gda/core",), ()),)

    with caplog.at_level(logging.DEBUG, logger=_IMPORT_LOGGER):
        collect_import_graph(tmp_path, batches, progress=None)

    assert {"INFO", "VERBOSE", "DEBUG"}.issubset({r.levelname for r in caplog.records})


# ==========================================================================
# GROUP 6: Integrity & Invariants
# Note: Frozen dataclass immutability for ImportEdgeRecord.
# ==========================================================================


@pytest.mark.integrity
def test_import_edge_record_is_immutable() -> None:
    """Verify ImportEdgeRecord rejects in-place attribute mutation."""
    edge = ImportEdgeRecord("B1", "gda.core.a", "gda.io.b", "gda.core", "gda.io", True, "violation")

    with pytest.raises(dataclasses.FrozenInstanceError):
        edge.boundary_violation = False  # type: ignore[misc]
