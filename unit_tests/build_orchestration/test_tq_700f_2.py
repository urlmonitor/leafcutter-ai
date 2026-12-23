"""
MODULE: unit_tests/build_orchestration/test_tq_700f_2.py
GOAL: TQ-700f-2 -- the green gate (verify_green_and_coverage) is the one
      definition of "now working": it judges the shared test-run step's answer,
      tells "no covering test" from "covering test failed", never counts
      xfailed / xpassed / skipped as passing, and cites the step's run_id.
BUSINESS CONTEXT: A green gate that miscounts a skipped or xfailed test lets
      unfinished work through; one that merges "uncovered" with "failing" hides
      which ACs have no test at all.
ARCHITECTURE: Real git clones, real covering tests, the real step and the real
      gate; CLI tests run the DEPLOYED fast_lane.py from the shared layout, the
      seam test spies (pass-through) on the gate's call of the step.
"""
from __future__ import annotations

import pytest

from unit_tests.build_orchestration._tq700f2_support import (
    FAIL,
    all_passing_clone,
    batch_clone,
    covering,
    deployed_scripts,
    failing_names,
    judged_answer,
    make_clone,
    module_source,
    run_green_cli,
    spy_green_gate,
)
from unit_tests.build_orchestration._fast_lane_test_support import _write_approved_ac


@pytest.mark.shared_layout_reader
def test_green_is_false_and_failing_tests_are_t2_t3_and_t4(tmp_path, shared_reference_layout):
    # covers: TQ-700f-2
    # angle: criterion
    """Batch FX-100a-1 (t1 pass, t2 xfail, t4 skip), -2 (none), -3 (t3 fails): green false, failing t2 t3 t4."""
    work, ac_root, ac_ids = batch_clone(tmp_path)
    _rc, verdict, _err = run_green_cli(deployed_scripts(shared_reference_layout), work, ac_root, ac_ids)
    assert verdict["green"] is False
    assert failing_names(verdict) == ["test_t2", "test_t3", "test_t4"]  # exact: t1 (passes) is absent
    assert verdict.get("run_id"), "the verdict must come from a step answer, so it carries that answer's run_id"


@pytest.mark.shared_layout_reader
def test_uncovered_ac_ids_are_exactly_fx_100a_2_not_fx_100a_3(tmp_path, shared_reference_layout):
    # covers: TQ-700f-2
    # angle: boundary
    """FX-100a-2 has no test -> uncovered; FX-100a-3's test exists and fails -> not uncovered (DC-2)."""
    work, ac_root, ac_ids = batch_clone(tmp_path)
    _rc, verdict, _err = run_green_cli(deployed_scripts(shared_reference_layout), work, ac_root, ac_ids)
    assert verdict["uncovered_ac_ids"] == ["FX-100a-2"]
    assert verdict["coverage_ok"] is False
    assert "test_t3" in failing_names(verdict)  # failing and uncovered stay two distinct results
    assert verdict.get("run_id"), "coverage is read from the step answer's covers field, so the verdict cites its run_id"


@pytest.mark.shared_layout_reader
def test_xfailed_xpassed_and_skipped_tests_never_count_as_passing(tmp_path, shared_reference_layout):
    # covers: TQ-700f-2
    # angle: discrimination
    """Each AC's only covering test is xfailed, xpassed or skipped; a fourth AC passes as the control row."""
    work = make_clone(tmp_path, {
        "tests/test_fx_states.py": module_source(
            covering("test_xf", "FX-100a-1", FAIL, decorator="@pytest.mark.xfail"),
            covering("test_xp", "FX-100a-2", decorator="@pytest.mark.xfail"),
            covering("test_sk", "FX-100a-3", decorator="@pytest.mark.skip(reason='later')"),
            covering("test_ok", "FX-100a-4"),
        ),
    })
    ac_root = tmp_path / "acs"
    ac_ids = ["FX-100a-1", "FX-100a-2", "FX-100a-3", "FX-100a-4"]
    for ac in ac_ids:
        _write_approved_ac(ac_root, ac)
    rc, verdict, _err = run_green_cli(deployed_scripts(shared_reference_layout), work, ac_root, ac_ids)
    assert verdict["green"] is False and rc == 1
    assert failing_names(verdict) == ["test_sk", "test_xf", "test_xp"]  # exact; the control test_ok is absent
    assert verdict["uncovered_ac_ids"] == []
    assert isinstance(verdict.get("run_id"), str) and verdict["run_id"]  # judged from the step's answer


def test_verdict_cites_the_run_id_of_the_judged_step_answer(tmp_path):
    # covers: TQ-700f-2
    # angle: seam
    """The gate asks the real step once; verdict.run_id equals that answer's run_id."""
    work, ac_root, ac_ids = batch_clone(tmp_path)
    verdict, calls = spy_green_gate(work, ac_root, ac_ids)
    answer = judged_answer(calls)
    assert answer["run_id"], "the real step must answer with a run_id"
    assert verdict.get("run_id") == answer["run_id"]
    by_name = {t["nodeid"].rsplit("::", 1)[-1]: t["outcome"] for t in answer["tests"]}
    assert by_name["test_t1"] == "passed"  # the gate judged this very answer
    assert "test_t2" in failing_names(verdict) and by_name["test_t2"] == "xfailed"


@pytest.mark.shared_layout_reader
def test_batch_where_every_covering_test_passes_is_green_and_coverage_ok(tmp_path, shared_reference_layout):
    # covers: TQ-700f-2
    # angle: boundary
    """Every AC has a passing covering test: green true, coverage_ok true, nothing failing or uncovered, exit 0."""
    work, ac_root, ac_ids = all_passing_clone(tmp_path)
    rc, verdict, err = run_green_cli(deployed_scripts(shared_reference_layout), work, ac_root, ac_ids)
    assert rc == 0, err
    assert verdict["green"] is True and verdict["coverage_ok"] is True
    assert failing_names(verdict) == [] and verdict["uncovered_ac_ids"] == []
    assert isinstance(verdict.get("run_id"), str) and verdict["run_id"]


@pytest.mark.shared_layout_reader
def test_fast_lane_cli_green_gate_judges_the_step_answer_and_exits_by_the_verdict(
    tmp_path, shared_reference_layout
):
    # covers: TQ-700f-2
    # angle: reachability
    """Deployed fast_lane.py CLI: JSON verdict with t2 t3 t4 failing, FX-100a-2 uncovered, run_id, exit code 1."""
    work, ac_root, ac_ids = batch_clone(tmp_path)
    rc, verdict, _err = run_green_cli(deployed_scripts(shared_reference_layout), work, ac_root, ac_ids)
    assert rc == 1
    assert verdict["green"] is False and verdict["coverage_ok"] is False
    assert failing_names(verdict) == ["test_t2", "test_t3", "test_t4"]
    assert verdict["uncovered_ac_ids"] == ["FX-100a-2"]
    assert isinstance(verdict.get("run_id"), str) and verdict["run_id"]
