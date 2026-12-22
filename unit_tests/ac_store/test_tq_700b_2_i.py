"""TQ-700b-2-i: the requested selection is compared as a set, so order never matters and one extra
test always does. The contract is in ``_tq700b2_support``; answers are real or derived from one."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700b1_support as B  # noqa: E402
import _tq700b2_support as S  # noqa: E402
import _tq700g1_support as G  # noqa: E402

_T = S.IDS


def _answer(template: dict, requested: list[str]) -> dict:
    """A passing run answer that requested *requested* and reports exactly those tests."""
    names = [n for n in ("t1", "t2", "t3", "t4") if _T[n] in requested]
    return S.with_facts(S.one_test_each(template, names), requested=requested)


@pytest.mark.shared_layout_reader
def test_same_selection_in_a_different_order_is_comparable_and_sorted(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-2-i
    # angle: boundary
    """Base [t1, t2, t3], current [t3, t1, t2]: comparable true, three sorted tests. Control: a
    selection that differs by one test is refused, so the check is not simply absent."""
    template = B.real_template(shared_reference_layout, tmp_path)
    compare = B.load_compare().compare_runs
    base = _answer(template, [_T["t1"], _T["t2"], _T["t3"]])
    current = _answer(template, [_T["t3"], _T["t1"], _T["t2"]])
    result = compare(base, current)
    assert result["comparable"] is True, result.get("differing")
    assert len(B.by_node(result)) == 3
    assert all(t["category"] in B.CATEGORIES for t in result["tests"])
    S.assert_refused(compare(base, _answer(template, [_T["t1"], _T["t2"]])), {"selection"})


@pytest.mark.shared_layout_reader
def test_selection_one_test_larger_is_refused_naming_selection_and_t4(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-2-i
    # angle: discrimination
    """Wrong versions caught: no selection condition, the selection compared as an ordered list
    (the reordered control would be refused), a check that always allows. t4 is named as requested
    in the current run only, and t1..t3 are not named."""
    template = B.real_template(shared_reference_layout, tmp_path)
    compare = B.load_compare().compare_runs
    three = [_T["t1"], _T["t2"], _T["t3"]]
    base = _answer(template, three)
    control = compare(base, _answer(template, [_T["t3"], _T["t1"], _T["t2"]]))
    assert control["comparable"] is True  # order is not a difference
    larger = _answer(template, [*three, _T["t4"]])
    named = S.assert_refused(compare(base, larger), {"selection"})
    item = named["selection"]
    assert _T["t4"] in B.dumps(item["current"]), item
    assert _T["t4"] not in B.dumps(item["base"]), item
    only_one_side = B.dumps(item)
    for kept in three:
        assert only_one_side.count(kept) == 0, (kept, item)  # only the lopsided id is named
    reverse = S.assert_refused(compare(larger, base), {"selection"})
    assert _T["t4"] in B.dumps(reverse["selection"]["base"])


@pytest.mark.shared_layout_reader
def test_selection_comparison_is_reachable_from_the_step(shared_reference_layout, tmp_path):
    # covers: TQ-700b-2-i
    # angle: reachability
    """The deployed step is given a recorded base answer (real, from the step itself) and a current
    request: a reordered current selection prints a sorted comparison and exits by its outcome; a
    selection one test larger prints runs_not_comparable naming t4 and exits 2."""
    root = G.make_project(tmp_path / "proj", {"test_cmp.py": S.ALL_PASS})
    layout = shared_reference_layout
    three = [_T["t1"], _T["t2"], _T["t3"]]
    recorded = S.write_recorded(tmp_path / "base.json", B.real_answer(layout, root, "--paths", *three))
    answer, status = S.step_with_base_answer(layout, root, recorded, _T["t3"], _T["t1"], _T["t2"])
    assert answer["comparable"] is True, (answer.get("reason"), answer.get("differing"))
    assert len(B.by_node(answer)) == 3
    assert status == G.EXIT_STATUS[answer["outcome"]] == 0
    answer, status = S.step_with_base_answer(layout, root, recorded, *three, _T["t4"])
    named = S.assert_refused(answer, {"selection"})
    assert _T["t4"] in B.dumps(named["selection"])
    assert status == G.EXIT_STATUS["error"]
