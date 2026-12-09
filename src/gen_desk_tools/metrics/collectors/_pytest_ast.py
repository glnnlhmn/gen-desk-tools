"""Path: src/gen_desk_tools/metrics/collectors/_pytest_ast.py

AST parsing, fixture extraction, and test discovery helpers for pytest_analyzer.

Operational Role:
    Isolates static Python AST inspection and filesystem traversal from suite
    aggregation logic so pytest_analyzer.py stays focused on telemetry modeling
    and reuse/shadowing rollups.

Classes:
    RawFixture: Internal AST representation of a fixture prior to reuse tallying.

Functions:
    parse_ast_safe: Parse a Python file into an AST, returning a SyntaxError string on failure.
    extract_conftest_fixtures: Extract top-level pytest fixture definitions from conftest.py.
    extract_markers_and_usefixtures: Separate pytest.mark names from usefixtures arguments.
    iter_test_functions: Collect top-level and Test* class test functions with decorators.
    discover_test_and_conftest_files: Locate scoped test_*.py and ancestor conftest.py files.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

from gen_desk_tools.metrics.config import BatchDefinition

__version__ = "1.1.0+build.1"

__all__ = [
    "IGNORED_PARAMS",
    "RawFixture",
    "discover_test_and_conftest_files",
    "extract_conftest_fixtures",
    "extract_markers_and_usefixtures",
    "iter_test_functions",
    "parse_ast_safe",
]

IGNORED_PARAMS = frozenset({"self", "cls"})


@dataclass(frozen=True)
class RawFixture:
    """Internal AST representation of a fixture prior to reuse aggregation."""

    conftest_path: str
    scope_dir: str
    name: str
    lineno: int
    fixture_scope: str
    autouse: bool
    parameterized: bool
    depends_on: tuple[str, ...]


def parse_ast_safe(file_path: Path) -> tuple[ast.Module | None, str]:
    """Parse a Python file into an AST, returning an error string on SyntaxError."""
    try:
        source = file_path.read_text(encoding="utf-8")
        return ast.parse(source, filename=str(file_path)), ""
    except SyntaxError as exc:
        return None, f"SyntaxError line {exc.lineno}: {exc.msg}"


def _is_fixture_decorator(node: ast.expr) -> ast.Call | ast.expr | None:
    """Return the decorator node if it represents @pytest.fixture or @fixture."""
    target = node.func if isinstance(node, ast.Call) else node
    if isinstance(target, ast.Name) and target.id == "fixture":
        return node
    if isinstance(target, ast.Attribute) and target.attr == "fixture":
        return node
    return None


def _str_kwarg(kw: ast.keyword, expected_name: str) -> str | None:
    """Return string value when kw matches expected_name with a string literal."""
    if (
        kw.arg == expected_name
        and isinstance(kw.value, ast.Constant)
        and isinstance(kw.value.value, str)
    ):
        return kw.value.value
    return None


def _extract_fixture_kwargs(decorator: ast.expr) -> tuple[str, bool, bool, str]:
    """Extract (scope, autouse, parameterized, custom_name) from a fixture decorator.

    Defaults to ("function", False, False, "") for bare @fixture decorators or
    omitted keyword arguments.
    """
    fixture_scope = "function"
    autouse = False
    parameterized = False
    custom_name = ""

    if not isinstance(decorator, ast.Call):
        return fixture_scope, autouse, parameterized, custom_name

    for kw in decorator.keywords:
        scope_val = _str_kwarg(kw, "scope")
        if scope_val is not None:
            fixture_scope = scope_val
            continue
        name_val = _str_kwarg(kw, "name")
        if name_val is not None:
            custom_name = name_val
            continue
        if kw.arg == "autouse" and isinstance(kw.value, ast.Constant):
            autouse = bool(kw.value.value)
        elif kw.arg == "params":
            parameterized = True

    return fixture_scope, autouse, parameterized, custom_name


def _fixture_from_node(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    rel_path: str,
    scope_dir: str,
) -> RawFixture | None:
    """Build a RawFixture if node carries a pytest fixture decorator, else None."""
    for dec in node.decorator_list:
        matched = _is_fixture_decorator(dec)
        if matched is None:
            continue
        f_scope, autouse, parameterized, custom_name = _extract_fixture_kwargs(matched)
        params = tuple(arg.arg for arg in node.args.args if arg.arg not in IGNORED_PARAMS)
        return RawFixture(
            conftest_path=rel_path,
            scope_dir=scope_dir,
            name=custom_name or node.name,
            lineno=int(node.lineno),
            fixture_scope=f_scope,
            autouse=autouse,
            parameterized=parameterized,
            depends_on=params,
        )
    return None


def extract_conftest_fixtures(
    conftest_path: Path,
    workspace_root: Path,
) -> list[RawFixture]:
    """Extract all top-level pytest fixture definitions from a conftest.py file.

    Records both fixture metadata and upstream fixture parameter dependencies.
    """
    tree, err = parse_ast_safe(conftest_path)
    if tree is None or err:
        return []

    rel_path = conftest_path.relative_to(workspace_root).as_posix()
    scope_dir = conftest_path.parent.relative_to(workspace_root).as_posix()
    found: list[RawFixture] = []

    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        raw_fix = _fixture_from_node(node, rel_path, scope_dir)
        if raw_fix is not None:
            found.append(raw_fix)

    return found


def _mark_attribute_name(dec: ast.expr) -> tuple[str | None, ast.Call | None]:
    """Return (mark_name, call_node) when dec is @pytest.mark.<name>(...), else (None, None)."""
    call_node = dec if isinstance(dec, ast.Call) else None
    target = call_node.func if call_node is not None else dec
    if (
        isinstance(target, ast.Attribute)
        and isinstance(target.value, ast.Attribute)
        and target.value.attr == "mark"
    ):
        return target.attr, call_node
    return None, None


def extract_markers_and_usefixtures(
    decorators: list[ast.expr],
) -> tuple[list[str], list[str]]:
    """Extract pytest.mark.<name> markers and usefixtures arguments from decorators.

    Separates @pytest.mark.usefixtures string literal arguments from regular
    marker names so fixture usage tracking remains accurate.
    """
    markers: list[str] = []
    used_fixtures: list[str] = []

    for dec in decorators:
        mark_name, call_node = _mark_attribute_name(dec)
        if mark_name is None:
            continue
        if mark_name == "usefixtures" and call_node is not None:
            for arg in call_node.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    used_fixtures.append(arg.value)
        else:
            markers.append(mark_name)

    return markers, used_fixtures


def iter_test_functions(
    tree: ast.Module,
) -> list[tuple[ast.FunctionDef | ast.AsyncFunctionDef, list[ast.expr]]]:
    """Collect top-level and Test* class-scoped test_* functions with inherited decorators."""
    items: list[tuple[ast.FunctionDef | ast.AsyncFunctionDef, list[ast.expr]]] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith(
            "test_"
        ):
            items.append((node, list(node.decorator_list)))
        elif isinstance(node, ast.ClassDef) and node.name.startswith("Test"):
            for child in node.body:
                if isinstance(
                    child, (ast.FunctionDef, ast.AsyncFunctionDef)
                ) and child.name.startswith("test_"):
                    # Merge class-level decorators ahead of method-level decorators.
                    items.append((child, list(node.decorator_list) + list(child.decorator_list)))
    return items


def _register_candidate_file(
    py_file: Path,
    batch_id: str,
    seen_tests: set[Path],
    test_files: list[tuple[str, Path]],
    conftest_files: set[Path],
) -> None:
    """Classify a single Python file as conftest.py or a deduplicated test_*.py file."""
    if py_file.name == "conftest.py":
        conftest_files.add(py_file)
    elif py_file.name.startswith("test_") and py_file not in seen_tests:
        seen_tests.add(py_file)
        test_files.append((batch_id, py_file))


def _collect_local_files(
    target: Path,
    batch_id: str,
    seen_tests: set[Path],
    test_files: list[tuple[str, Path]],
    conftest_files: set[Path],
) -> None:
    """Collect conftest.py and deduplicated test_*.py files from target (file or dir)."""
    if target.is_file():
        _register_candidate_file(target, batch_id, seen_tests, test_files, conftest_files)
        return

    for py_file in sorted(target.rglob("*.py")):
        if "__pycache__" in py_file.parts:
            continue
        _register_candidate_file(py_file, batch_id, seen_tests, test_files, conftest_files)


def _collect_ancestor_conftests(
    start_target: Path,
    workspace_root: Path,
    conftest_files: set[Path],
) -> None:
    """Walk upward from start_target to tests/ and collect shared conftest.py files."""
    current = start_target if start_target.is_dir() else start_target.parent
    tests_root = workspace_root / "tests"
    while current != workspace_root and current != current.parent:
        ancestor_cf = current / "conftest.py"
        if ancestor_cf.exists():
            conftest_files.add(ancestor_cf)
        if current == tests_root:
            break
        current = current.parent


def discover_test_and_conftest_files(
    workspace_root: Path,
    batches: tuple[BatchDefinition, ...],
) -> tuple[list[tuple[str, Path]], tuple[Path, ...]]:
    """Discover scoped test_*.py files and all relevant conftest.py files."""
    test_files: list[tuple[str, Path]] = []
    seen_tests: set[Path] = set()
    conftest_files: set[Path] = set()

    for batch in batches:
        for rel_test in batch.test_paths:
            target = workspace_root / rel_test
            if not target.exists():
                continue
            _collect_local_files(target, batch.id, seen_tests, test_files, conftest_files)
            _collect_ancestor_conftests(target, workspace_root, conftest_files)

    return test_files, tuple(sorted(conftest_files))
