"""TQ-700c-1: a failing test for unfinished work is reported failed under a masking caller.

Each test drives the DEPLOYED ``run_tests.py`` (shared reference layout) as a subprocess with the
caller's ``AC_ENFORCE_STRICT`` removed, over a project whose enforcement plugin would turn the
failing test of a not-done AC (``FX-100a-1``, ``work_status: todo``) into an xfail.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700c1_support as C  # noqa: E402


@pytest.mark.shared_layout_reader
def test_failing_test_for_unfinished_work_is_failed_with_verbatim_message_under_a_masking_environment(
        shared_reference_layout, tmp_path):
    # covers: TQ-700c-1
    # angle: discrimination
    """Wrong versions caught: strict taken from the caller's environment, the strict child
    environment dropped, or an xfail downgrade reported as the outcome. The control run proves
    the fixture really is masked when strict is off, so the failed outcome is not vacuous."""
    root, store = C.make_project(tmp_path)
    masked = C.bare_pytest(root, store)
    assert masked.returncode == 0, ("control: the fixture must be masked without strict",
                                    masked.stdout, masked.stderr)
    assert "xfail" in masked.stdout.lower(), masked.stdout
    answer = C.S.one_object(C.run_step(shared_reference_layout, root, store, None))
    entry = C.by_function(answer)["test_fails"]
    assert entry["outcome"] == "failed", entry
    assert entry["outcome"] not in ("xfailed", "skipped"), entry
    assert C.FAIL_MESSAGE in (entry["message"] or ""), entry
    assert [c["ac_id"] for c in entry["covers"]] == [C.AC_ID], entry  # TQ-700c-3 shape
    # A caller that switches strict off explicitly ("0") masks just as an unset one does; the step
    # must still not take its strict value from the caller (an unset caller cannot tell those apart).
    answer = C.S.one_object(C.run_step(shared_reference_layout, root, store, "0"))
    entry = C.by_function(answer)["test_fails"]
    assert entry["outcome"] == "failed", entry
    assert answer["strict"] is True, answer


@pytest.mark.shared_layout_reader
def test_passing_test_beside_the_failing_one_is_passed(shared_reference_layout, tmp_path):
    # covers: TQ-700c-1
    # angle: criterion
    """test_holds is passed in the same run as the failing test (strict must not change it)."""
    root, store = C.make_project(tmp_path)
    answer = C.S.one_object(C.run_step(shared_reference_layout, root, store, None))
    tests = C.by_function(answer)
    assert sorted(tests) == ["test_fails", "test_holds"], tests
    assert tests["test_holds"]["outcome"] == "passed", tests["test_holds"]
    assert answer["collected"] == 2, answer


@pytest.mark.shared_layout_reader
def test_run_outcome_is_failed_and_strict_is_true(shared_reference_layout, tmp_path):
    # covers: TQ-700c-1
    # angle: criterion
    """The run outcome is failed (exit 1) and strict is true, with the caller's strict unset."""
    root, store = C.make_project(tmp_path)
    proc = C.run_step(shared_reference_layout, root, store, None)
    answer = C.S.one_object(proc)
    assert answer["outcome"] == "failed", answer
    assert answer["strict"] is True, answer
    assert answer["exit_code"] == 1, answer
    assert proc.returncode == 1, proc.stderr


@pytest.mark.shared_layout_reader
def test_regression_ki_tq_011_masking_and_node_check_xfail_masking(shared_reference_layout, tmp_path):
    # covers: TQ-700c-1
    # angle: discrimination
    """KI-TQ-011 (masking makes the local run exit 0) and the node-check xfail masking: a test that
    fails because a script check fails is masked by a bare run, and the step reports it failed.

    Wrong versions caught: an xfail downgrade reported as the test outcome; a step that runs
    without the strict child environment (the run would exit 0 and report passed)."""
    root, store = C.make_project(tmp_path, broken_script=True)
    masked = C.bare_pytest(root, store)
    assert masked.returncode == 0, ("control: a bare run is masked and exits 0",
                                    masked.stdout, masked.stderr)
    proc = C.run_step(shared_reference_layout, root, store, None)
    answer = C.S.one_object(proc)
    tests = C.by_function(answer)
    assert answer["outcome"] == "failed", answer
    assert proc.returncode == 1, proc.stderr
    assert tests["test_fails"]["outcome"] == "failed", tests["test_fails"]
    check = tests["test_script_check_of_a_broken_script"]
    assert check["outcome"] == "failed", check
    assert "BROKEN-SCRIPT-CHECK-FAILED" in (check["message"] or ""), check
    assert not [t for t in answer["tests"] if t["outcome"] in ("xfailed", "skipped")], answer["tests"]
    assert tests["test_holds"]["outcome"] == "passed", tests["test_holds"]
