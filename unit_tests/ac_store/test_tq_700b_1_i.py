"""TQ-700b-1-i: one requested test missing at the base is absent there; the baseline stands.

Regression check for catalog section 3 defect 4 (a recovered baseline naming one id absent from
main discards the whole baseline). Both runs are REAL answers printed by the deployed step; the
base run requests t9 by node id although main does not have it, so the base answer holds a real
not-run / not_collected entry for it and ends error for that test-level reason only.

The two discrimination tests go through the deployed step itself (``--compare-base``), so their
red is an assertion on the step's answer, never an import failure.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700b1_support as S  # noqa: E402
import _tq700g1_support as G  # noqa: E402

_FILE = "tests/test_rec.py"
_T1, _T2, _T9 = (f"{_FILE}::test_t1", f"{_FILE}::test_t2", f"{_FILE}::test_t9")
_MAIN = "def test_t1():\n    assert True\n\n\ndef test_t2():\n    assert False\n"
_FEATURE = _MAIN + "\n\ndef test_t9():\n    assert False\n"
_EXTRA = "def test_t10():\n    assert False\n"
_T10 = "tests/test_extra.py::test_t10"


def _recovered_pair(layout: Path, tmp_path: Path) -> tuple[dict, dict]:
    """Real base answer (main, three ids requested) and real current answer (feature tree)."""
    main = G.make_project(tmp_path / "main", {"test_rec.py": _MAIN})
    feature = G.make_project(tmp_path / "feature", {"test_rec.py": _FEATURE})
    ids = ["--paths", _T1, _T2, _T9]
    return S.real_answer(layout, main, *ids), S.real_answer(layout, feature, *ids)


@pytest.mark.shared_layout_reader
def test_test_missing_at_the_base_is_sorted_absent_at_base(shared_reference_layout, tmp_path):
    # covers: TQ-700b-1-i
    # angle: criterion
    """t9 exists only on the feature branch: sorted absent_at_base, base outcome none."""
    base, current = _recovered_pair(shared_reference_layout, tmp_path)
    result = S.load_compare().compare_runs(base, current)
    got = S.by_node(result)[_T9]
    assert got["category"] == "absent_at_base", got
    assert got["base_outcome"] is None, got
    assert got["current_outcome"] == "failed", got


@pytest.mark.shared_layout_reader
def test_other_requested_tests_keep_their_own_base_and_current_sorting(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-1-i
    # angle: criterion
    """t1 (passes on main, passes now) and t2 (fails on main, fails now) next to the absent t9."""
    base, current = _recovered_pair(shared_reference_layout, tmp_path)
    sorted_by = S.by_node(S.load_compare().compare_runs(base, current))
    assert (sorted_by[_T1]["category"], sorted_by[_T1]["base_outcome"],
            sorted_by[_T1]["current_outcome"]) == ("unchanged_passing", "passed", "passed")
    assert (sorted_by[_T2]["category"], sorted_by[_T2]["base_outcome"],
            sorted_by[_T2]["current_outcome"]) == ("already_failing", "failed", "failed")


@pytest.mark.shared_layout_reader
def test_one_absent_id_does_not_refuse_or_discard_the_comparison(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-1-i
    # angle: discrimination
    """Wrong versions caught: one absent id discards the whole baseline (empty tests), refuses
    the comparison, or is read as a run-level error. Exactly three entries, comparable true.
    Driven through the deployed step, which makes the base run at the recovered base ref."""
    root = tmp_path / "proj"
    sha = S.git_project(root, {"test_rec.py": _MAIN}, {"test_rec.py": _FEATURE})
    answer, _ = S.compare_via_step(shared_reference_layout, root, sha, _T1, _T2, _T9)
    assert answer.get("comparable") is True, (answer.get("outcome"), answer.get("reason"))
    assert answer.get("reason") != "run_not_judgeable"
    assert len(answer["tests"]) == 3, [t["nodeid"] for t in answer["tests"]]
    assert sorted(t["nodeid"] for t in answer["tests"]) == sorted([_T1, _T2, _T9])
    assert sorted(t["category"] for t in answer["tests"]) == [
        "absent_at_base", "already_failing", "unchanged_passing"]


@pytest.mark.shared_layout_reader
def test_regression_catalog_defect_4_recovered_baseline_naming_one_absent_id(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-1-i
    # angle: discrimination
    """Defect 4 regression, run through the step itself: the recovered baseline from a main that
    lacks t9 still stands. A control naming only t1 and t2 sorts those two tests identically, so
    the absent id changes only its own entry. Wrong version caught: dropping absent_at_base for
    a missing id (t9 then reads newly_failing or vanishes)."""
    layout = shared_reference_layout
    root = tmp_path / "proj"
    sha = S.git_project(root, {"test_rec.py": _MAIN}, {"test_rec.py": _FEATURE})
    three, _ = S.compare_via_step(layout, root, sha, _T1, _T2, _T9)
    two, _ = S.compare_via_step(layout, root, sha, _T1, _T2)
    with_absent, control = S.sorted_tests(three), S.sorted_tests(two)
    assert len(control) == 2, sorted(control)
    for node in (_T1, _T2):
        assert with_absent[node] == control[node], node
    assert with_absent[_T9]["category"] == "absent_at_base"
    assert with_absent[_T9]["category"] != "newly_failing"
    # A whole file the base never had, reached through a directory request: the base reports
    # nothing at all for its test (no not-run entry), and it is still absent_at_base.
    root2 = tmp_path / "proj2"
    sha2 = S.git_project(root2, {"test_rec.py": _MAIN},
                         {"test_rec.py": _MAIN, "test_extra.py": _EXTRA})
    by_dir, _ = S.compare_via_step(layout, root2, sha2, "tests")
    whole = S.sorted_tests(by_dir)
    assert whole[_T10]["category"] == "absent_at_base", whole[_T10]
    assert whole[_T10]["base_outcome"] is None, whole[_T10]
    assert whole[_T1]["category"] == "unchanged_passing", whole[_T1]
