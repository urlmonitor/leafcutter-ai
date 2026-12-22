"""
MODULE: unit_tests/build_orchestration/test_tq_700f_1.py
GOAL: TQ-700f-1 -- verify_red_baseline judges the shared test-run step's answer
      (by nodeid), cites its run_id and copies interpreter and strict from it.
BUSINESS CONTEXT: One definition of "failing as expected": the gate reads the
      step's answer instead of running pytest itself.
ARCHITECTURE: Real git clones, the real step and the real gate; the in-process
      tests spy (pass-through) on the gate's subprocess call of the step.
"""
from __future__ import annotations

import pytest

from unit_tests.build_orchestration._tq700f1_support import (
    AC,
    deployed_scripts,
    error_file,
    green_file,
    judged_answer,
    make_clone,
    names,
    red_file,
    run_gate_cli,
    spy_gate,
)

# Only tests that request shared_reference_layout carry shared_layout_reader: the
# integrity plugin counts every marked test as a consumer of the published layout.


def _three_new_tests(tmp_path):
    return make_clone(tmp_path, {
        "tests/test_fx_red.py": red_file("test_t_red"),
        "tests/test_fx_err.py": error_file("test_t_err"),
        "tests/test_fx_green.py": green_file("test_t_green"),
    })


def test_red_gate_lists_red_inconclusive_and_green_at_baseline_from_the_steps_answer(tmp_path):
    # covers: TQ-700f-1
    # angle: criterion
    """Gate partitions t_red / t_err / t_green and gets them from the step's answer."""
    work = _three_new_tests(tmp_path)
    verdict, calls = spy_gate(work)
    assert verdict["gate_passed"] is True
    assert names(verdict["red"]) == {"test_t_red"}
    assert names(verdict["inconclusive"]) == {"test_t_err"}
    assert names(verdict["green_at_baseline"]) == {"test_t_green"}
    # Source of the results is the step: exactly one step answer was judged.
    judged_answer(calls)


def test_gate_asks_the_step_by_nodeid_so_the_error_test_has_its_own_entry(tmp_path):
    # covers: TQ-700f-1
    # angle: seam
    """The request names three nodeids and the answer has an entry for each, t_err included."""
    work = _three_new_tests(tmp_path)
    _verdict, calls = spy_gate(work)
    answer = judged_answer(calls)
    argv = calls[0]["argv"]
    for fn in ("test_t_red", "test_t_err", "test_t_green"):
        assert any("::" in a and a.endswith(f"::{fn}") for a in argv), (
            f"request must name {fn} by nodeid (path::name); argv={argv}"
        )
    assert names(answer["tests"]) >= {"test_t_red", "test_t_err", "test_t_green"}


def test_verdict_cites_the_run_id_and_every_listed_outcome_equals_the_answers(tmp_path):
    # covers: TQ-700f-1
    # angle: seam
    """verdict.run_id == answer.run_id and each listed outcome equals the answer's."""
    work = _three_new_tests(tmp_path)
    verdict, calls = spy_gate(work)
    answer = judged_answer(calls)
    assert verdict.get("run_id") == answer["run_id"]
    by_id = {t["nodeid"]: t["outcome"] for t in answer["tests"]}
    listed = verdict["red"] + verdict["inconclusive"] + verdict["green_at_baseline"]
    assert len(listed) == 3  # exact count, not a one-sided bound
    for entry in listed:
        assert entry["nodeid"] in by_id, f"{entry['nodeid']} absent from the answer"
        assert entry["outcome"] == by_id[entry["nodeid"]]


def test_verdict_interpreter_and_strict_equal_the_answers(tmp_path):
    # covers: TQ-700f-1
    # angle: seam
    """interpreter ({path, version}) and strict are copied from the answer."""
    work = _three_new_tests(tmp_path)
    verdict, calls = spy_gate(work)
    answer = judged_answer(calls)
    assert verdict.get("interpreter") == answer["interpreter"]
    assert isinstance(answer["interpreter"], dict)
    assert verdict.get("strict") is answer["strict"] is True


@pytest.mark.shared_layout_reader
def test_only_a_collection_error_among_new_tests_fails_no_red_outcome_among_new_tests(
    tmp_path, shared_reference_layout
):
    # covers: TQ-700f-1
    # angle: discrimination
    """t_err alone: gate fails (exit 1); a control run with t_red added passes."""
    only_err = make_clone(tmp_path / "only_err", {"tests/test_fx_err.py": error_file("test_t_err")})
    rc, verdict, _ = run_gate_cli(deployed_scripts(shared_reference_layout), only_err)
    assert rc == 1
    assert verdict["gate_passed"] is False
    assert verdict["reason"] == "no_red_outcome_among_new_tests"
    assert names(verdict["inconclusive"]) == {"test_t_err"}
    assert names(verdict["red"]) == set()
    assert verdict.get("run_id"), "verdict must cite the step answer's run_id"

    control = make_clone(tmp_path / "control", {
        "tests/test_fx_err.py": error_file("test_t_err"),
        "tests/test_fx_red.py": red_file("test_t_red"),
    })
    rc2, verdict2, _ = run_gate_cli(deployed_scripts(shared_reference_layout), control)
    assert rc2 == 0 and verdict2["gate_passed"] is True


@pytest.mark.shared_layout_reader
def test_fast_lane_cli_red_gate_runs_the_deployed_step_and_exits_by_the_verdict(
    tmp_path, shared_reference_layout
):
    # covers: TQ-700f-1
    # angle: reachability
    """Deployed fast_lane.py CLI: JSON verdict, exit 0, run_id and interpreter from the step."""
    work = _three_new_tests(tmp_path)
    rc, verdict, stderr = run_gate_cli(deployed_scripts(shared_reference_layout), work)
    assert rc == 0, stderr
    assert verdict["gate_passed"] is True
    assert names(verdict["red"]) == {"test_t_red"}
    assert names(verdict["inconclusive"]) == {"test_t_err"}
    assert names(verdict["green_at_baseline"]) == {"test_t_green"}
    assert isinstance(verdict.get("run_id"), str) and verdict["run_id"]
    assert isinstance(verdict.get("interpreter"), dict) and verdict.get("strict") is True
    assert AC  # the tag id the fixture covers
