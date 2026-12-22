"""TQ-700b-2: comparability of two runs is judged on the facts that matter, and refusals name them.

``scripts/ac_store/_rt_compare.py`` sorts tests today but never checks that the two runs were made
the same way, and the base run the step makes itself resolves its interpreter inside the base
checkout. The contract these tests pin is in ``_tq700b2_support``. Run answers are real (printed by
the deployed step) or derived from one real answer, never typed from scratch.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700b1_support as B  # noqa: E402
import _tq700b2_support as S  # noqa: E402


def _other_version(version: str) -> str:
    return "3.11.9" if version != "3.11.9" else "3.10.1"


@pytest.mark.shared_layout_reader
def test_self_made_base_run_uses_the_current_interpreter_and_strict_value(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-2
    # angle: criterion
    """The base run the step makes itself in a checkout with no .venv names the workspace's own
    .venv interpreter (path and version) and the same strict value as the current run."""
    root = tmp_path / "proj"
    sha = S.workspace_with_venv(root, {"test_cmp.py": B.CMP_PASS_BASE},
                                {"test_cmp.py": B.CMP_CURRENT})
    answer, _status = B.compare_via_step(shared_reference_layout, root, sha, S.FILE)
    base, current = answer["base"], answer["current"]
    # the workspace really resolves to its own .venv (so the test cannot pass on the fallback)
    assert current["interpreter"]["path"].endswith(".venv/bin/python"), current["interpreter"]
    assert current["interpreter_source"] == "venv"
    assert base["interpreter"] == current["interpreter"], (base["interpreter"], current["interpreter"])
    assert base["interpreter"]["version"] == current["interpreter"]["version"]
    assert base["strict"] is True and current["strict"] is True
    assert base["strict"] == current["strict"]


@pytest.mark.shared_layout_reader
def test_self_made_base_comparison_is_comparable_and_sorts_every_test(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-2
    # angle: criterion
    """Same real scenario: comparable true, and each of the five tests carries a category. The
    premise (both runs made with the same interpreter) is asserted so an over-lenient comparison
    that never looked at the facts cannot satisfy it."""
    root = tmp_path / "proj"
    sha = S.workspace_with_venv(root, {"test_cmp.py": B.CMP_PASS_BASE},
                                {"test_cmp.py": B.CMP_CURRENT})
    answer, _status = B.compare_via_step(shared_reference_layout, root, sha, S.FILE)
    assert answer["comparable"] is True, (answer.get("reason"), answer.get("differing"))
    assert answer["base"]["interpreter"] == answer["current"]["interpreter"]
    sorted_by = B.by_node(answer)
    assert len(sorted_by) == 5, sorted(sorted_by)
    assert all(t["category"] in B.CATEGORIES for t in answer["tests"])
    assert answer["differing"] == []


@pytest.mark.shared_layout_reader
def test_fresh_and_rebuilt_layouts_stay_comparable(shared_reference_layout, tmp_path):
    # covers: TQ-700b-2
    # angle: boundary
    """Base layout fresh, current rebuilt: comparable true and both tests sorted. Control: a base
    whose layout was refused is not comparable and names layout (so the check is not a no-op)."""
    template = B.real_template(shared_reference_layout, tmp_path)
    base = S.with_facts(S.one_test_each(template), layout="fresh", prepared_copy="/ws/.leafcutter")
    current = S.with_facts(S.one_test_each(template), layout="rebuilt", prepared_copy="/ws/.leafcutter")
    result = B.load_compare().compare_runs(base, current)
    assert result["comparable"] is True, result.get("differing")
    assert len(result["tests"]) == 2
    assert all(t["category"] in B.CATEGORIES for t in result["tests"])
    refused = B.load_compare().compare_runs(S.with_facts(base, layout="refused"), current)
    S.assert_refused(refused, {"layout"})


@pytest.mark.shared_layout_reader
def test_recorded_base_with_a_different_interpreter_is_refused_naming_interpreter(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-2
    # angle: discrimination
    """Wrong versions caught: dropping the path condition (version-only difference passes),
    dropping the version condition (path-only difference passes), a check that always allows."""
    template = B.real_template(shared_reference_layout, tmp_path)
    current = S.one_test_each(template)
    real = current["interpreter"]
    compare = B.load_compare().compare_runs
    control = compare(S.one_test_each(template), current)  # equal interpreter: comparable
    assert control["comparable"] is True and len(control["tests"]) == 2
    cases = {
        "path_and_version": {"path": S.OTHER_INTERPRETER["path"], "version": "3.11.9"},
        "path_only": {"path": S.OTHER_INTERPRETER["path"], "version": real["version"]},
        "version_only": {"path": real["path"], "version": _other_version(real["version"])},
    }
    for label, different in cases.items():
        recorded = S.with_facts(S.one_test_each(template), interpreter=different)
        result = compare(recorded, current)
        named = S.assert_refused(result, {"interpreter"})
        shown = B.dumps(named["interpreter"])
        for value in (different["path"], different["version"], real["path"], real["version"]):
            assert value in shown, (label, value, shown)
        assert B.dumps(named["interpreter"]["base"]) != B.dumps(named["interpreter"]["current"]), label


@pytest.mark.shared_layout_reader
def test_equal_interpreter_with_different_interpreter_source_is_comparable(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-2
    # angle: boundary
    """Equal path and version with sources "venv" and "current": comparable true. Control: a
    different path with the very same differing sources is refused (the source label never
    decides either way)."""
    template = B.real_template(shared_reference_layout, tmp_path)
    compare = B.load_compare().compare_runs
    base = S.with_facts(S.one_test_each(template), source="venv")
    current = S.with_facts(S.one_test_each(template), source="current")
    assert base["interpreter"] == current["interpreter"]
    result = compare(base, current)
    assert result["comparable"] is True, result.get("differing")
    assert len(result["tests"]) == 2
    other = S.with_facts(current, interpreter=S.OTHER_INTERPRETER)
    S.assert_refused(compare(base, other), {"interpreter"})


@pytest.mark.shared_layout_reader
def test_refusal_names_every_differing_fact_strict_selection_layout(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-2
    # angle: discrimination
    """Wrong versions caught: dropping the strict, selection or layout condition, a refusal that
    names only the first differing fact, a check that always allows."""
    template = B.real_template(shared_reference_layout, tmp_path)
    compare = B.load_compare().compare_runs
    both = ["tests/test_cmp.py::test_t1", "tests/test_cmp.py::test_t2"]
    base = S.with_facts(S.one_test_each(template), strict=True, requested=both,
                        layout="fresh", prepared_copy=None)
    assert compare(base, S.with_facts(base))["comparable"] is True  # control: identical facts

    strict = S.assert_refused(compare(base, S.with_facts(base, strict=False)), {"strict"})
    assert (strict["strict"]["base"], strict["strict"]["current"]) == (True, False)

    selection = S.assert_refused(
        compare(base, S.with_facts(base, requested=[both[0]])), {"selection"})
    assert both[1] in B.dumps(selection["selection"])

    refused_layout = S.assert_refused(
        compare(base, S.with_facts(base, layout="refused")), {"layout"})
    assert "refused" in B.dumps(refused_layout["layout"])
    imported = S.assert_refused(
        compare(base, S.with_facts(base, prepared_copy="/ws/.leafcutter")), {"layout"})
    assert "/ws/.leafcutter" in B.dumps(imported["layout"])
    reverse = S.assert_refused(
        compare(S.with_facts(base, prepared_copy="/ws/.leafcutter"), base), {"layout"})
    assert "/ws/.leafcutter" in B.dumps(reverse["layout"])

    two = S.with_facts(base, strict=False, layout="refused")
    S.assert_refused(compare(base, two), {"strict", "layout"})
    every = S.with_facts(base, strict=False, layout="refused", requested=[both[0]],
                         interpreter=S.OTHER_INTERPRETER)
    S.assert_refused(compare(base, every), {"strict", "layout", "selection", "interpreter"})
