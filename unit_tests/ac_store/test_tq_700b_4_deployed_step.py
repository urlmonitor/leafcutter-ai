"""TQ-700b-4 reachability: the DEPLOYED run_tests.py checks out the base and restores the workspace.

Runs the deployed step as a subprocess with ``--compare-base`` on a dirty git workspace, reads the
printed answer and the exit status, and confirms the workspace is as it was.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700b4_support as S  # noqa: E402
import _tq700g1_support as G  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_checks_out_base_and_restores_the_workspace(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-4
    # angle: reachability
    """Printed base commit is B's full hash (clean), current is C's (dirty); the workspace is
    unchanged afterwards; the exit status is taken from the comparison's own outcome."""
    ws = S.make_workspace(tmp_path / "ws")
    before = S.snapshot(ws)
    answer, proc = S.compare_answer(shared_reference_layout, ws)
    assert answer["comparable"] is True, (answer.get("reason"), answer.get("cause"))
    assert answer["base"]["commit"] == ws.base_sha, answer["base"]["commit"]
    assert answer["base"]["commit_dirty"] is False
    assert answer["current"]["commit"] == ws.head_sha
    assert answer["current"]["commit_dirty"] is True
    assert answer["outcome"] in G.OUTCOMES
    assert proc.returncode == G.EXIT_STATUS[answer["outcome"]], (proc.returncode, answer["outcome"])
    after = S.snapshot(ws)
    assert after == before, [k for k in before if before[k] != after[k]]
