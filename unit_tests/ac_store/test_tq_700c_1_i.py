"""TQ-700c-1-i: no caller can ask for a non-strict run; strict is reported from what tests saw.

Each test drives the DEPLOYED ``run_tests.py`` (shared reference layout) as a subprocess. The
fixture test ``test_observer`` writes the ``AC_ENFORCE_STRICT`` value present in its own process.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700c1_support as C  # noqa: E402


@pytest.mark.shared_layout_reader
def test_failing_test_fixture_reports_one_and_strict_true_in_both_runs(
        shared_reference_layout, tmp_path):
    # covers: TQ-700c-1-i
    # angle: criterion
    """Caller strict "0" and caller strict "" both give failed, an observer that saw "1", strict true."""
    for caller in ("0", ""):
        root, store = C.make_project(tmp_path / f"caller_{caller or 'empty'}", observer=True)
        answer = C.S.one_object(C.run_step(shared_reference_layout, root, store, caller))
        tests = C.by_function(answer)
        assert tests["test_fails"]["outcome"] == "failed", (caller, tests["test_fails"])
        assert C.observed(root) == "1", (caller, C.observed(root))
        assert answer["strict"] is True, (caller, answer)
        assert answer["outcome"] == "failed", (caller, answer)


@pytest.mark.shared_layout_reader
def test_no_strict_option_starts_no_session_and_answers_request_invalid(
        shared_reference_layout, tmp_path):
    # covers: TQ-700c-1-i
    # angle: failure
    """--no-strict is refused: error / request_invalid, exit_code null, and no test ran.

    Wrong version caught: accepting the option silently and running without strict."""
    root, store = C.make_project(tmp_path, observer=True)
    proc = C.run_step(shared_reference_layout, root, store, None, extra=["--no-strict"])
    answer = C.S.one_object(proc)
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "request_invalid", answer
    assert answer["exit_code"] is None, answer
    assert answer["tests"] == [], answer
    assert C.observed(root) is None, "a test session was started"
    assert proc.returncode == C.S.EXIT_STATUS["error"], proc.stderr


@pytest.mark.shared_layout_reader
def test_project_that_resets_strict_to_zero_is_error_strict_not_observed_with_warning(
        shared_reference_layout, tmp_path):
    # covers: TQ-700c-1-i
    # angle: failure
    """A project resetting strict to 0 in-session: observer sees 0, strict false, error /
    strict_not_observed, one warning naming 0.

    Wrong versions caught: strict taken from the step's own setting (it would stay true), and a
    run that reports its masked tests as a plain failed/passed outcome."""
    root, store = C.make_project(tmp_path, observer=True, conftest=C.SET_ZERO)
    proc = C.run_step(shared_reference_layout, root, store, None)
    answer = C.S.one_object(proc)
    assert C.observed(root) == "0", C.observed(root)
    assert answer["strict"] is False, answer
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "strict_not_observed", answer
    assert len(answer["warnings"]) == 1, answer["warnings"]
    assert "0" in answer["warnings"][0], answer["warnings"]
    assert proc.returncode == C.S.EXIT_STATUS["error"], proc.stderr


@pytest.mark.shared_layout_reader
def test_strict_is_never_true_when_tests_observed_another_value(shared_reference_layout, tmp_path):
    # covers: TQ-700c-1-i
    # angle: boundary
    """Observed 0, empty and unset each give strict false; the observed 1 control gives true.

    Wrong version caught: strict derived from the step's own setting or from the command text."""
    cases = {"zero": (C.SET_ZERO, "0"), "empty": (C.SET_EMPTY, ""), "unset": (C.SET_UNSET, C.UNSET),
             "control": (None, "1")}
    for name, (conftest, seen) in cases.items():
        root, store = C.make_project(tmp_path / name, observer=True, conftest=conftest)
        answer = C.S.one_object(C.run_step(shared_reference_layout, root, store, None))
        assert C.observed(root) == seen, (name, C.observed(root))
        if name == "control":
            assert answer["strict"] is True, (name, answer)
        else:
            assert answer["strict"] is False, (name, answer)
            assert answer["reason"] == "strict_not_observed", (name, answer)
