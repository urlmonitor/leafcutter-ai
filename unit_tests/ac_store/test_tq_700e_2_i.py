"""TQ-700e-2-i: a run killed from outside is incomplete / killed; a dead worker is a test error."""

from __future__ import annotations

import re
import signal
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700e2_support as T  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_run_killed_by_signal_9_is_incomplete_killed_with_the_termination_status(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-2-i
    # angle: failure
    """A pytest process killed with signal 9 answers incomplete / killed, exit_code -9."""
    answer, status = T.answer_of(shared_reference_layout, T.kill_request(tmp_path))
    assert answer["outcome"] == "incomplete", answer
    assert answer["reason"] == "killed", answer
    assert answer["exit_code"] == -int(signal.SIGKILL), answer
    assert answer["collected"] == 3, answer
    assert status == S.EXIT_STATUS["incomplete"]


@pytest.mark.shared_layout_reader
def test_first_test_passed_and_the_rest_not_run_after_a_kill(shared_reference_layout, tmp_path):
    # covers: TQ-700e-2-i
    # angle: failure
    """The first test is passed; the second and third are not-run."""
    answer, _ = T.answer_of(shared_reference_layout, T.kill_request(tmp_path))
    assert len(answer["tests"]) == 3, answer
    assert T.entry(answer, "test_first")["outcome"] == "passed", answer
    for name in ("test_second", "test_third"):
        item = T.entry(answer, name)
        assert (item["outcome"], item["kind"]) == ("not-run", "not-run"), item


@pytest.mark.shared_layout_reader
def test_killed_run_reports_no_test_failed(shared_reference_layout, tmp_path):
    # covers: TQ-700e-2-i
    # angle: discrimination
    """The killed answer holds no failed entry.

    Wrong versions caught: a killed run reported as failing tests; the killed condition dropped
    (a -9 exit read as failed or error); a killed run whose results are discarded.
    """
    answer, _ = T.answer_of(shared_reference_layout, T.kill_request(tmp_path))
    assert answer["outcome"] == "incomplete" and answer["reason"] == "killed", answer
    T.no_failed_anywhere(answer)
    assert {t["outcome"] for t in answer["tests"]} == {"passed", "not-run"}, answer


@pytest.mark.shared_layout_reader
def test_worker_death_is_error_worker_crashed_and_other_tests_keep_their_results(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-2-i
    # angle: failure
    """A worker killed with signal 9 in test_w: test_w is error / worker_crashed naming the
    worker, the other tests keep their results, the run is error (not incomplete, not failed)."""
    import xdist  # noqa: F401 - the scenario needs a parallel run; missing xdist must fail loudly

    answer, status = T.answer_of(shared_reference_layout, T.worker_request(tmp_path))
    crashed = T.entry(answer, "test_w")
    assert crashed["outcome"] == "error", crashed
    assert crashed.get("reason") == "worker_crashed", crashed
    assert re.search(r"gw\d+", crashed.get("message") or ""), crashed
    assert T.entry(answer, "test_ok_a")["outcome"] == "passed", answer
    assert T.entry(answer, "test_ok_b")["outcome"] == "passed", answer
    assert answer["outcome"] == "error", answer
    assert answer["outcome"] not in ("incomplete", "failed")
    assert status == S.EXIT_STATUS["error"]


@pytest.mark.shared_layout_reader
def test_step_cli_reports_a_killed_run_as_incomplete(shared_reference_layout, tmp_path):
    # covers: TQ-700e-2-i
    # angle: reachability
    """The deployed run_tests.py, as a subprocess on the self-killing fixture: stdout says
    incomplete / killed and the process exit status is the incomplete status 3."""
    proc = S.run_step(shared_reference_layout, T.kill_request(tmp_path))
    answer = S.one_object(proc)
    assert answer["outcome"] == "incomplete" and answer["reason"] == "killed", answer
    assert answer["exit_code"] == -int(signal.SIGKILL), answer
    assert proc.returncode == S.EXIT_STATUS["incomplete"], proc.returncode
    assert T.entry(answer, "test_first")["outcome"] == "passed", answer
