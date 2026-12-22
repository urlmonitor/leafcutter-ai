"""
MODULE: unit_tests/build_orchestration/test_tq_700f_1_i.py
GOAL: TQ-700f-1-i -- a strictly-marked expected-to-fail new test is reported
      xfailed by the step (no red verdict) and counted red by the gate alone.
BUSINESS CONTEXT: Regression check for the red-form half of KI-TQ-011; the step
      stays neutral on red, verify_red_baseline decides.
ARCHITECTURE: Real step, real gate, real strictly-marked fixture test.
"""
from __future__ import annotations

import pytest

from unit_tests.build_orchestration._fast_lane_test_support import _write
from unit_tests.build_orchestration._tq700f1_support import (
    covering_test,
    deployed_scripts,
    judged_answer,
    make_clone,
    names,
    run_gate_cli,
    run_step,
    spy_gate,
)

# Only tests that request shared_reference_layout carry shared_layout_reader: the
# integrity plugin counts every marked test as a consumer of the published layout.
_NODEID = "tests/test_fx_xs.py::test_t_xs"
_RED_KEYS = {"red", "is_red", "red_verdict", "verdict"}


def _xs_file() -> str:
    return covering_test(
        "test_t_xs",
        "assert value() == 1",
        header="from fx_code import value\nimport pytest",
        decorator="@pytest.mark.xfail(strict=True)",
    )


def _xs_clone(tmp_path, value: int = 0):
    work = make_clone(tmp_path, {
        "tests/test_fx_xs.py": _xs_file(),
        "tests/fx_code.py": f"def value():\n    return {value}\n",
    })
    return work


def _entry(answer: dict) -> dict:
    matches = [t for t in answer["tests"] if t["nodeid"].endswith("::test_t_xs")]
    assert len(matches) == 1, f"expected one entry for t_xs, got {answer['tests']}"
    return matches[0]


@pytest.mark.shared_layout_reader
def test_step_answer_reports_the_strict_xfail_test_xfailed_without_a_red_verdict(
    tmp_path, shared_reference_layout
):
    # covers: TQ-700f-1-i
    # angle: criterion
    """Step answer: outcome xfailed for t_xs, and no red field anywhere in it."""
    work = _xs_clone(tmp_path)
    answer = run_step(deployed_scripts(shared_reference_layout), work, [_NODEID])
    entry = _entry(answer)
    assert entry["outcome"] == "xfailed"
    assert not (_RED_KEYS & set(entry)), f"step entry carries a red verdict: {entry}"
    assert not (_RED_KEYS & set(answer)), "step answer carries a red verdict"


def test_gate_counts_the_xfailed_new_test_red_and_passes(tmp_path):
    # covers: TQ-700f-1-i
    # angle: criterion
    """Gate lists t_xs red and passes, from the step's answer (one step call judged)."""
    work = _xs_clone(tmp_path)
    verdict, calls = spy_gate(work)
    assert verdict["gate_passed"] is True
    assert names(verdict["red"]) == {"test_t_xs"}
    assert names(verdict["green_at_baseline"]) == set()
    assert judged_answer(calls)["run_id"] == verdict.get("run_id")


@pytest.mark.shared_layout_reader
def test_step_reports_failed_with_the_strict_unexpected_pass_message_once_the_code_lands(
    tmp_path, shared_reference_layout
):
    # covers: TQ-700f-1-i
    # angle: discrimination
    """Before: xfailed. After the code lands: failed + pytest's XPASS(strict) message.

    The gate then judges the landed state from that same answer: t_xs is red as failed
    with the strict message, and the verdict says the run was strict, so the stale mark
    cannot pass unnoticed.
    """
    scripts = deployed_scripts(shared_reference_layout)
    work = _xs_clone(tmp_path, value=0)
    before = _entry(run_step(scripts, work, [_NODEID]))
    assert before["outcome"] == "xfailed"  # control: not failed while the code is absent

    _write(work / "tests" / "fx_code.py", "def value():\n    return 1\n")
    after = _entry(run_step(scripts, work, [_NODEID]))
    assert after["outcome"] == "failed", f"unexpected pass must fail, got {after}"
    assert after["outcome"] != "xpassed"
    assert "XPASS(strict)" in str(after.get("message")), after

    verdict, calls = spy_gate(work)
    answer = judged_answer(calls)
    judged = [e for e in verdict["red"] if e["nodeid"].endswith("::test_t_xs")]
    assert len(judged) == 1 and judged[0]["outcome"] == "failed", verdict
    assert "XPASS(strict)" in str(judged[0].get("message")), judged
    assert verdict.get("run_id") == answer["run_id"]
    assert answer["strict"] is True and verdict.get("strict") is True, verdict


def test_regression_ki_tq_011_red_form_executes_the_step_and_the_gate(tmp_path):
    # covers: TQ-700f-1-i
    # angle: discrimination
    """Step and gate both run: step is red-neutral, gate alone counts xfailed as red."""
    work = _xs_clone(tmp_path)
    verdict, calls = spy_gate(work)
    answer = judged_answer(calls)
    entry = _entry(answer)
    assert entry["outcome"] == "xfailed"
    assert not (_RED_KEYS & set(entry)) and not (_RED_KEYS & set(answer))
    red = [e for e in verdict["red"] if e["nodeid"].endswith("::test_t_xs")]
    assert len(red) == 1
    assert red[0]["nodeid"] == entry["nodeid"] and red[0]["outcome"] == entry["outcome"]
    assert verdict["gate_passed"] is True


@pytest.mark.shared_layout_reader
def test_fast_lane_cli_counts_a_strict_xfail_new_test_red(tmp_path, shared_reference_layout):
    # covers: TQ-700f-1-i
    # angle: reachability
    """Deployed CLI: t_xs under red, exit 0, verdict cites the step's run_id."""
    work = _xs_clone(tmp_path)
    rc, verdict, stderr = run_gate_cli(deployed_scripts(shared_reference_layout), work)
    assert rc == 0, stderr
    assert names(verdict["red"]) == {"test_t_xs"}
    assert verdict.get("run_id")
