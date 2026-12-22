"""
MODULE: unit_tests/build_orchestration/test_tq_700f_1_ii.py
GOAL: TQ-700f-1-ii -- the red gate's verdict comes from the step's answer alone,
      whatever a test writer's report claims.
BUSINESS CONTEXT: Regression check for the red-definition half of
      KI-TQ-20260901-1655: no second definition of red beside the gate.
ARCHITECTURE: Real step and gate; the writer's report is a real file placed in
      the worktree and in an environment variable, varied across three runs.
"""
from __future__ import annotations

import pytest

from unit_tests.build_orchestration._tq700f1_support import (
    deployed_scripts,
    error_file,
    judged_answer,
    make_clone,
    names,
    red_file,
    run_gate_cli,
    spy_gate,
)

# Only tests that request shared_reference_layout carry shared_layout_reader: the
# integrity plugin counts every marked test as a consumer of the published layout.

_REPORT = "writer_report.md"


def _clone(tmp_path, claim: str | None):
    work = make_clone(tmp_path, {
        "tests/test_fx_red.py": red_file("test_t_red"),
        "tests/test_fx_err1.py": error_file("test_t_err1"),
        "tests/test_fx_err2.py": error_file("test_t_err2"),
    })
    if claim is not None:
        (work / _REPORT).write_text(f"test-writer report: {claim}\n", encoding="utf-8")
    return work


def _env(work):
    return {"TEST_WRITER_REPORT": str(work / _REPORT)}


def _strip(verdict: dict) -> dict:
    return {k: v for k, v in verdict.items() if k != "run_id"}


def test_verdict_lists_red_and_two_inconclusive_citing_the_step_run_id(tmp_path):
    # covers: TQ-700f-1-ii
    # angle: criterion
    """t_red red; t_err1 and t_err2 inconclusive; run_id equals the step answer's."""
    verdict, calls = spy_gate(_clone(tmp_path, "3 of 3 new tests red"))
    answer = judged_answer(calls)
    assert verdict["gate_passed"] is True
    assert names(verdict["red"]) == {"test_t_red"}
    assert names(verdict["inconclusive"]) == {"test_t_err1", "test_t_err2"}
    assert len(verdict["inconclusive"]) == 2
    assert verdict.get("run_id") == answer["run_id"]


def test_verdict_is_identical_whether_the_writer_report_is_present_absent_or_zero_of_three(
    tmp_path,
):
    # covers: TQ-700f-1-ii
    # angle: discrimination
    """Three runs (3 of 3 / absent / 0 of 3) give equal verdicts apart from run_id."""
    verdicts = []
    for label, claim in (("present", "3 of 3 new tests red"), ("absent", None), ("zero", "0 of 3 new tests red")):
        verdict, calls = spy_gate(_clone(tmp_path / label, claim))
        assert verdict.get("run_id") == judged_answer(calls)["run_id"], label
        verdicts.append(_strip(verdict))
    assert verdicts[0] == verdicts[1] == verdicts[2]
    assert names(verdicts[0]["red"]) == {"test_t_red"}  # equality alone could hold for an empty verdict


def test_regression_ki_tq_20260901_1655_red_definition_executes_the_step_and_the_gate(tmp_path):
    # covers: TQ-700f-1-ii
    # angle: discrimination
    """A report claiming every new test red (non-zero exit rule) must not turn errors red."""
    verdict, calls = spy_gate(_clone(tmp_path, "3 of 3 new tests red (non-zero exit)"))
    answer = judged_answer(calls)
    by_name = {t["nodeid"].rsplit("::", 1)[-1]: t for t in answer["tests"]}
    assert by_name["test_t_red"]["outcome"] == "failed"
    assert by_name["test_t_err1"]["kind"] == "absence" or by_name["test_t_err1"]["outcome"] == "error"
    assert names(verdict["red"]) == {"test_t_red"}
    assert names(verdict["inconclusive"]) == {"test_t_err1", "test_t_err2"}
    assert verdict.get("run_id") == answer["run_id"]


@pytest.mark.shared_layout_reader
def test_fast_lane_cli_red_verdict_ignores_the_writer_report(tmp_path, shared_reference_layout):
    # covers: TQ-700f-1-ii
    # angle: reachability
    """Deployed CLI with a contradictory report: t_red red, t_err1/t_err2 inconclusive."""
    work = _clone(tmp_path, "3 of 3 new tests red")
    rc, verdict, stderr = run_gate_cli(deployed_scripts(shared_reference_layout), work, env=_env(work))
    assert rc == 0, stderr
    assert names(verdict["red"]) == {"test_t_red"}
    assert names(verdict["inconclusive"]) == {"test_t_err1", "test_t_err2"}
    assert isinstance(verdict.get("run_id"), str) and verdict["run_id"]
