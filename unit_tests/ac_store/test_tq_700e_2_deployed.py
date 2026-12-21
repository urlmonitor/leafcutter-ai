"""TQ-700e-2 reachability: the deployed run_tests.py reports a timeout as incomplete on stdout."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700e2_support as T  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_reports_a_timeout_as_incomplete(shared_reference_layout, tmp_path):
    # covers: TQ-700e-2
    # angle: reachability
    """Runs the deployed step as a subprocess with a 5-second budget; its stdout and exit status
    are the consumed result: incomplete / timeout, exit status 3, budget 5, nothing failed."""
    proc = S.run_step(shared_reference_layout, T.timeout_request(tmp_path))
    answer = S.one_object(proc)
    assert answer["outcome"] == "incomplete" and answer["reason"] == "timeout", answer
    assert answer["budget_seconds"] == 5, answer
    assert proc.returncode == S.EXIT_STATUS["incomplete"], proc.returncode
    T.no_failed_anywhere(answer)
