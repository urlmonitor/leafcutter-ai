"""
MODULE: unit_tests/build_orchestration/test_tq_700f_2_i.py
GOAL: TQ-700f-2-i -- a test from the red baseline that no longer runs is never
      counted as now working: the green gate requests the red-baseline tests by
      exact nodeid and judges each by its own entry.
BUSINESS CONTEXT: A renamed red test disappears from a path run, and a passing
      test under a new name must not stand in for it.
ARCHITECTURE: Real git clones, real covering tests, the real step; the gate is
      asked through its CLI option --red-baseline-nodeids (comma-separated
      nodeids relative to the test root), run from the DEPLOYED layout.
"""
from __future__ import annotations

import pytest

from unit_tests.build_orchestration._tq700f2_support import (
    baseline_args,
    baseline_clone,
    deployed_scripts,
    failing_names,
    named_entries,
    run_green_cli,
)


def _judge(layout, tmp_path, *, renamed):
    work, ac_root, baseline = baseline_clone(tmp_path, renamed=renamed)
    return run_green_cli(deployed_scripts(layout), work, ac_root, ["FX-100a-1"], baseline_args(baseline))


@pytest.mark.shared_layout_reader
def test_red_baseline_test_that_is_not_collected_makes_green_false_naming_it(
    tmp_path, shared_reference_layout
):
    # covers: TQ-700f-2-i
    # angle: discrimination
    """t2 renamed to t2_new: green false, t2 named with outcome not-run and reason not_collected."""
    rc, verdict, _err = _judge(shared_reference_layout, tmp_path, renamed=True)
    assert verdict["green"] is False and rc == 1
    missing = [e for e in named_entries(verdict) if str(e["nodeid"]).endswith("::test_t2")]
    assert len(missing) == 1, f"t2 must be named exactly once; verdict={verdict}"
    assert missing[0]["outcome"] == "not-run"
    assert missing[0]["reason"] == "not_collected"
    assert "test_t1" not in failing_names(verdict)  # control: the surviving baseline test passes


@pytest.mark.shared_layout_reader
def test_a_new_passing_test_does_not_stand_in_for_the_missing_one(tmp_path, shared_reference_layout):
    # covers: TQ-700f-2-i
    # angle: discrimination
    """t2_new passes (same file, same AC) while t2 is missing; green stays false and t2_new is not the answer."""
    _rc, verdict, _err = _judge(shared_reference_layout, tmp_path, renamed=True)
    assert verdict["green"] is False
    assert failing_names(verdict) == ["test_t2"]  # exactly the missing baseline test; t2_new is no stand-in


@pytest.mark.shared_layout_reader
def test_both_baseline_tests_passing_by_their_original_nodeids_is_green(tmp_path, shared_reference_layout):
    # covers: TQ-700f-2-i
    # angle: boundary
    """t1 and t2 both present and passing by their original nodeids: green true, exit 0."""
    rc, verdict, err = _judge(shared_reference_layout, tmp_path, renamed=False)
    assert rc == 0, err
    assert verdict["green"] is True
    assert failing_names(verdict) == []
    assert isinstance(verdict.get("run_id"), str) and verdict["run_id"]


@pytest.mark.shared_layout_reader
def test_fast_lane_cli_green_gate_names_the_missing_baseline_test(tmp_path, shared_reference_layout):
    # covers: TQ-700f-2-i
    # angle: reachability
    """Deployed fast_lane.py CLI with --red-baseline-nodeids: green false, t2 named not-run/not_collected, exit 1."""
    rc, verdict, _err = _judge(shared_reference_layout, tmp_path, renamed=True)
    assert rc == 1
    assert verdict["green"] is False
    entry = next(e for e in named_entries(verdict) if str(e["nodeid"]).endswith("::test_t2"))
    assert (entry["outcome"], entry["reason"]) == ("not-run", "not_collected")
