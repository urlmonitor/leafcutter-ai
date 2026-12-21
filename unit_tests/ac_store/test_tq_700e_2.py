"""TQ-700e-2: a run that ran out of time is incomplete / timeout, never failing test ids.

Each test executes the DEPLOYED test-run step from the shared reference layout on a project whose
``test_slow`` sleeps 30 seconds against an explicit 5-second budget.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700e2_support as T  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_run_over_its_time_budget_is_incomplete_timeout_and_states_five_seconds(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-2
    # angle: failure
    """A run past its 5-second budget answers incomplete / timeout with budget_seconds 5."""
    answer, status = T.answer_of(shared_reference_layout, T.timeout_request(tmp_path))
    assert answer["outcome"] == "incomplete", answer
    assert answer["reason"] == "timeout", answer
    assert answer["budget_seconds"] == 5, answer
    assert status == S.EXIT_STATUS["incomplete"]
    # the cut-off run still states what it had collected before the budget ran out
    assert answer["collected"] == 2, answer
    assert answer["duration_seconds"] < 25, answer  # stopped near the budget, not after the sleep
    # control row: a run inside its budget is not a timeout
    quick = S.make_project(tmp_path / "q", {"test_q.py": S.PASSING})
    ok, _ = T.answer_of(shared_reference_layout,
                        S.path_request(quick, "tests/test_q.py", "--budget-seconds", "5"))
    assert ok["outcome"] == "passed" and ok["reason"] is None, ok


@pytest.mark.shared_layout_reader
def test_fast_test_passed_and_slow_test_not_run_after_a_timeout(shared_reference_layout, tmp_path):
    # covers: TQ-700e-2
    # angle: failure
    """test_fast keeps its result; test_slow, which never finished, is not-run with kind not-run."""
    answer, _ = T.answer_of(shared_reference_layout, T.timeout_request(tmp_path))
    assert len(answer["tests"]) == 2, answer
    assert T.entry(answer, "test_fast")["outcome"] == "passed", answer
    slow = T.entry(answer, "test_slow")
    assert (slow["outcome"], slow["kind"]) == ("not-run", "not-run"), slow


@pytest.mark.shared_layout_reader
def test_timeout_reports_no_test_failed(shared_reference_layout, tmp_path):
    # covers: TQ-700e-2
    # angle: discrimination
    """The timed-out answer holds no failed entry and no failing-ids list.

    Wrong versions caught: the fix reverted; a timeout reported as failing nodeids (the
    interrupted test marked failed); an answer that is empty of tests (nothing proven).
    """
    answer, _ = T.answer_of(shared_reference_layout, T.timeout_request(tmp_path))
    assert answer["outcome"] == "incomplete", answer
    T.no_failed_anywhere(answer)
    assert {t["outcome"] for t in answer["tests"]} == {"passed", "not-run"}, answer


@pytest.mark.shared_layout_reader
def test_regression_ki_tq_20260914_1050_timeout_reported_as_failing_nodeids(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-2
    # angle: discrimination
    """KI-TQ-20260914-1050: executes the step on a run over its budget; incomplete, not failed.

    Wrong versions caught: the fix reverted (timeout read as a failure); the timeout condition
    dropped (a cut-short run read as failed or error); results of the cut-off run discarded.
    """
    answer, status = T.answer_of(shared_reference_layout, T.timeout_request(tmp_path))
    assert answer["outcome"] != "failed", answer
    assert answer["outcome"] == "incomplete" and answer["reason"] == "timeout", answer
    assert status == S.EXIT_STATUS["incomplete"] != S.EXIT_STATUS["failed"]
    assert answer["collected"] == 2, answer
    T.no_failed_anywhere(answer)
    # control row: a genuinely failing run in the same step IS failed
    bad = S.make_project(tmp_path / "bad", {"test_bad.py": S.FAILING})
    failed, _ = T.answer_of(shared_reference_layout, S.path_request(bad, "tests/test_bad.py"))
    assert failed["outcome"] == "failed", failed
