"""TQ-700a-3 reachability: the DEPLOYED run_tests.py answers a missing requested test."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700a3_support as A  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_answers_a_missing_requested_test_from_the_consumer_layout(
        shared_reference_layout, tmp_path):
    # covers: TQ-700a-3
    # angle: reachability
    """Run the deployed step as a subprocess; two entries, error outcome, and exit status 2 follow."""
    proc = S.run_step(shared_reference_layout, A.present_and_missing_request(tmp_path))
    answer = S.one_object(proc)
    assert sorted(t["nodeid"] for t in answer["tests"]) == sorted([A.ONE, A.GONE]), answer["tests"]
    assert A.only_entry(answer, A.GONE).get("reason") == "not_collected", answer["tests"]
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "requested_test_not_collected", answer
    assert proc.returncode == S.EXIT_STATUS["error"], proc.returncode
