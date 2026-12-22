"""TQ-700b-1: each test in a before-and-after comparison is sorted into exactly one category.

The comparison module ``scripts/ac_store/_rt_compare.py`` does not exist yet (see
``_tq700b1_support`` for the contract pinned here). Run answers are produced by the real deployed
step from the shared reference layout; the table rows derive their variants from a real answer.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700b1_support as S  # noqa: E402
import _tq700g1_support as G  # noqa: E402
from tests.conftest import load_fixture  # noqa: E402

_ROWS = load_fixture("test_tq_700b_1/sorting_rule_rows")
_FILE = "tests/test_cmp.py"
_IDS = {n: f"{_FILE}::test_{n}" for n in ("t1", "t2", "t3", "t4", "t5")}
_RUN_LEVEL_REASONS = (
    "project_package_not_importable", "test_interpreter_unusable", "request_invalid",
    "step_internal_error", "ac_store_unreadable", "internal_error", "usage_error",
)


def _five_test_pair(template: dict) -> tuple[dict, dict]:
    """Base and current answers for t1..t5: the criteria's scenario (t4 does not exist at base)."""
    i = _IDS
    base = S.derive(template, [
        S.entry(i["t1"], "passed"), S.entry(i["t2"], "failed", "test_failed"),
        S.entry(i["t3"], "failed", "test_failed"), S.entry(i["t5"], "passed")])
    current = S.derive(template, [
        S.entry(i["t1"], "failed", "test_failed"), S.entry(i["t2"], "failed", "test_failed"),
        S.entry(i["t3"], "passed"), S.entry(i["t4"], "failed", "test_failed"),
        S.entry(i["t5"], "passed")])
    return base, current


@pytest.mark.shared_layout_reader
def test_each_test_is_sorted_into_exactly_one_of_the_five_categories(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-1
    # angle: criterion
    """t1 newly_failing, t2 already_failing, t3 fixed, t4 absent_at_base, t5 unchanged_passing."""
    template = S.real_template(shared_reference_layout, tmp_path)
    base, current = _five_test_pair(template)
    comparison = S.load_compare().compare_runs(base, current)
    assert comparison["comparable"] is True, comparison.get("reason")
    sorted_by = S.by_node(comparison)  # also fails when any test is sorted twice
    assert len(comparison["tests"]) == 5, [t["nodeid"] for t in comparison["tests"]]
    assert {n: sorted_by[i]["category"] for n, i in _IDS.items()} == {
        "t1": "newly_failing", "t2": "already_failing", "t3": "fixed",
        "t4": "absent_at_base", "t5": "unchanged_passing"}
    assert all(t["category"] in S.CATEGORIES for t in comparison["tests"])


@pytest.mark.shared_layout_reader
def test_each_sorted_entry_records_base_and_current_outcome(shared_reference_layout, tmp_path):
    # covers: TQ-700b-1
    # angle: criterion
    """Every entry carries both outcomes, each copied from its own run (not swapped)."""
    template = S.real_template(shared_reference_layout, tmp_path)
    base, current = _five_test_pair(template)
    comparison = S.load_compare().compare_runs(base, current)
    sorted_by = S.by_node(comparison)
    for item in comparison["tests"]:
        missing = [f for f in S.ENTRY_FIELDS if f not in item]
        assert not missing, (item, missing)
    seen = {n: (sorted_by[i]["base_outcome"], sorted_by[i]["current_outcome"])
            for n, i in _IDS.items()}
    # distinct base and current values per row: a swap or a copy of one side shows up here
    assert seen == {"t1": ("passed", "failed"), "t2": ("failed", "failed"),
                    "t3": ("failed", "passed"), "t4": (None, "failed"),
                    "t5": ("passed", "passed")}
    assert all(sorted_by[i]["file"] == _FILE for i in _IDS.values())


@pytest.mark.shared_layout_reader
def test_comparison_answer_embeds_both_complete_run_answers(shared_reference_layout, tmp_path):
    # covers: TQ-700b-1
    # angle: seam
    """Two REAL run answers (printed by the deployed step on two real trees) go into the
    comparison; each comes back unchanged and holds every run field on its own."""
    layout = shared_reference_layout
    base_root = G.make_project(tmp_path / "base", {"test_cmp.py": S.CMP_PASS_BASE})
    cur_root = G.make_project(tmp_path / "cur", {"test_cmp.py": S.CMP_CURRENT})
    base = S.real_answer(layout, base_root, "--paths", _FILE)
    current = S.real_answer(layout, cur_root, "--paths", _FILE)
    comparison = S.load_compare().compare_runs(base, current)
    missing = [f for f in S.COMPARISON_FIELDS if f not in comparison]
    assert not missing, missing
    for side, original in (("base", base), ("current", current)):
        embedded = comparison[side]
        assert embedded == original, side  # embedded unchanged, not re-parsed or trimmed
        assert not [f for f in G.RUN_FIELDS if f not in embedded], side
        assert embedded["run_id"] == original["run_id"]
    assert comparison["base"]["run_id"] != comparison["current"]["run_id"]
    # the real producer's output is consumed: the sorting reads the real per-test entries
    sorted_by = S.by_node(comparison)
    assert sorted_by[_IDS["t1"]]["category"] == "newly_failing"
    assert sorted_by[_IDS["t4"]]["category"] == "absent_at_base"


@pytest.mark.shared_layout_reader
@pytest.mark.parametrize("row", _ROWS, ids=[r["id"] for r in _ROWS])
def test_sorting_rule_table_each_row_sorts_as_the_table_states(
        row, shared_reference_layout, tmp_path):
    # covers: TQ-700b-1
    # angle: boundary
    """One case per table row (both sides): category and both recorded outcomes."""
    template = S.real_template(shared_reference_layout, tmp_path)
    node = f"{_FILE}::test_row"
    sibling = f"{_FILE}::test_sibling"
    base_entries = []
    for kind, outcome, reason in row["base"]:
        if kind == "":
            base_entries.append(S.entry(node, outcome, reason))
        elif kind == "FILE":
            base_entries.append(S.entry(_FILE, outcome, reason))
        else:
            base_entries.append(S.entry(sibling, outcome, reason))
    cur_outcome, cur_reason = row["current"]
    current_entries = [S.entry(node, cur_outcome, cur_reason)]
    if any(kind == "SIBLING" for kind, _, _ in row["base"]):
        current_entries.append(S.entry(sibling, "passed"))
    comparison = S.load_compare().compare_runs(S.derive(template, base_entries),
                                               S.derive(template, current_entries))
    assert comparison["comparable"] is True, (row["id"], comparison.get("reason"))
    sorted_by = S.by_node(comparison)
    assert set(sorted_by) == {e["nodeid"] for e in current_entries}, sorted(sorted_by)
    got = sorted_by[node]
    assert got["category"] == row["category"], (row["id"], got)
    assert got["base_outcome"] == row["base_outcome"], (row["id"], got)
    assert got["current_outcome"] == row["current_outcome"], (row["id"], got)


@pytest.mark.shared_layout_reader
def test_comparison_with_an_incomplete_run_is_refused_run_incomplete(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-1
    # angle: failure
    """Either run incomplete: comparable false, outcome error, run_incomplete, no sorted test.
    Control: the same tests with both runs complete are sorted (5 entries)."""
    layout = shared_reference_layout
    template = S.real_template(layout, tmp_path)
    base, current = _five_test_pair(template)
    compare = S.load_compare().compare_runs
    assert len(compare(base, current)["tests"]) == 5  # control row
    cut_base = {**base, "outcome": "incomplete", "reason": "timeout"}
    cut_current = {**current, "outcome": "incomplete", "reason": "timeout"}
    # a REAL cut-short run: budget 3 s against a sleeping test
    slow_root = G.make_project(tmp_path / "slow", {"test_slow.py": G.SLOW})
    real_cut = S.real_answer(layout, slow_root, "--paths", "tests/test_slow.py",
                             "--budget-seconds", "3")
    assert real_cut["outcome"] == "incomplete", real_cut["outcome"]
    for label, b, c in (("base", cut_base, current), ("current", base, cut_current),
                        ("real_current", base, real_cut)):
        result = compare(b, c)
        assert result["comparable"] is False, label
        assert result["outcome"] == "error", label
        assert result["reason"] == "run_incomplete", (label, result["reason"])
        assert result["tests"] == [], label


@pytest.mark.shared_layout_reader
@pytest.mark.parametrize("reason", _RUN_LEVEL_REASONS)
@pytest.mark.parametrize("side", ("base", "current"))
def test_comparison_with_a_run_level_error_is_refused_run_not_judgeable(
        side, reason, shared_reference_layout, tmp_path):
    # covers: TQ-700b-1
    # angle: failure
    """A run-level error on either side: run_not_judgeable, naming the run and its reason."""
    template = S.real_template(shared_reference_layout, tmp_path)
    base, current = _five_test_pair(template)
    broken = S.run_level_answer(template, reason)
    result = S.load_compare().compare_runs(
        broken if side == "base" else base, broken if side == "current" else current)
    assert result["comparable"] is False
    assert result["outcome"] == "error"
    assert result["reason"] == "run_not_judgeable", result["reason"]
    assert result["tests"] == []
    named = S.dumps({k: result.get(k) for k in ("differing", "cause", "message", "detail")})
    assert side in named and reason in named, (side, reason, named)


@pytest.mark.shared_layout_reader
def test_test_level_errors_in_the_base_run_are_compared_test_by_test(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-1
    # angle: boundary
    """A base that ended error only from a collection_error file, a setup error, worker_crashed
    and requested_test_not_collected is still comparable, and every test is sorted."""
    template = S.real_template(shared_reference_layout, tmp_path)
    f1, f2 = "tests/test_a.py", "tests/test_b.py"
    base = S.derive(template, [
        S.entry(f1, "error", "collection_error"),                    # file-level, no per-test entry
        S.entry(f"{f2}::test_setup", "error", "test_error"),         # setup or teardown error
        S.entry(f"{f2}::test_crash", "not-run", "worker_crashed"),
        S.entry(f"{f2}::test_asked", "not-run", "not_collected"),  # the requested test never collected
        S.entry(f"{f2}::test_good", "passed")])
    assert base["outcome"] == "error"
    current = S.derive(template, [
        S.entry(f"{f1}::test_in_broken_file", "failed", "test_failed"),
        S.entry(f"{f2}::test_setup", "passed"),
        S.entry(f"{f2}::test_crash", "failed", "test_failed"),
        S.entry(f"{f2}::test_asked", "failed", "test_failed"),
        S.entry(f"{f2}::test_good", "failed", "test_failed")])
    result = S.load_compare().compare_runs(base, current)
    assert result["comparable"] is True, result.get("reason")
    sorted_by = S.by_node(result)
    assert len(sorted_by) == 5, sorted(sorted_by)
    assert {k.split("::")[1]: v["category"] for k, v in sorted_by.items()} == {
        "test_in_broken_file": "newly_failing", "test_setup": "fixed",
        "test_crash": "newly_failing", "test_asked": "absent_at_base",
        "test_good": "newly_failing"}
    assert sorted_by[f"{f1}::test_in_broken_file"]["base_outcome"] == "error"
