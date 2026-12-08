"""Path: tests/test_gen_desk_tools/test_core/test_config_properties.py

Hypothesis property-based tests for deep_merge and unit tests for
list_registered_projects in gen_desk_tools.core.config.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from gen_desk_tools.core import config as core_config
from gen_desk_tools.core.config import deep_merge, list_registered_projects

__version__ = "1.0.2+build.1"

_SCALAR_ST = st.one_of(st.integers(), st.booleans(), st.text(max_size=12))
_NESTED_DICT_ST = st.recursive(
    st.dictionaries(st.text(min_size=1, max_size=8), _SCALAR_ST, max_size=4),
    lambda children: st.dictionaries(
        st.text(min_size=1, max_size=8),
        st.one_of(_SCALAR_ST, children),
        max_size=4,
    ),
    max_leaves=8,
)


# ==========================================================================
# GROUP 2: Core Logic & Hypothesis Properties
# Note: Non-mutation, identity, and override precedence for deep_merge.
# ==========================================================================


@pytest.mark.unit
@given(base=_NESTED_DICT_ST, override=_NESTED_DICT_ST)
def test_deep_merge_never_mutates_inputs_and_preserves_empty_identity(
    base: dict[str, Any],
    override: dict[str, Any],
) -> None:
    """Verify deep_merge leaves inputs untouched and satisfies empty-dict identity."""
    base_before = copy.deepcopy(base)
    override_before = copy.deepcopy(override)

    merged = deep_merge(base, override)

    assert base == base_before
    assert override == override_before
    assert deep_merge(base, {}) == base
    assert deep_merge({}, override) == override
    assert isinstance(merged, dict)


@pytest.mark.unit
def test_list_registered_projects_reads_explicit_and_discovered_registries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify list_registered_projects handles explicit, discovered, empty, and missing files."""
    registry = tmp_path / "gen_desk_tools.toml"
    registry.write_text(
        '[projects.gen-desk-tools]\nroot = "."\n\n[projects.gen-desk]\nroot = "."\n',
        encoding="utf-8",
    )
    assert list_registered_projects(config_path=registry) == ("gen-desk", "gen-desk-tools")
    assert list_registered_projects(start_dir=tmp_path) == ("gen-desk", "gen-desk-tools")

    flat_cfg = tmp_path / "flat.toml"
    flat_cfg.write_text('[logging]\nlog_level = "INFO"\n', encoding="utf-8")
    assert list_registered_projects(config_path=flat_cfg) == ()

    monkeypatch.setattr(core_config, "find_registry_file", lambda start_dir=None: None)
    assert list_registered_projects(start_dir=tmp_path) == ()
