"""TQ-700g-3 reachability: the DEPLOYED run_tests_answer.py reads a reply from standard input."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g3_support as R  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_answer_reader_runs_from_the_consumer_layout(shared_reference_layout):
    # covers: TQ-700g-3
    # angle: reachability
    """Run the deployed reader as a subprocess on an unreadable reply: error / answer_unreadable."""
    for reply in (R.EMPTY, R.TRUNCATED, R.TRACEBACK):
        result, proc = R.read(shared_reference_layout, reply)
        R.assert_unreadable(result, reply, "deployed")
        assert "failing_tests" not in result and "tests" not in result, result
        assert proc.returncode != 0, proc.returncode
