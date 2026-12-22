"""TQ-700a-2: the deployed step reports a scoped pass as scoped, from the consumer layout.

Runs the deployed run_tests.py from the shared reference layout (never a build.py of its own) as a
subprocess and reads the answer it prints.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700a2_support as A  # noqa: E402
import _tq700a1_support as W  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_reports_a_scoped_pass_as_scoped(shared_reference_layout, tmp_path):
    # covers: TQ-700a-2
    # angle: reachability
    """The deployed step prints whole_suite false for the AC-id request and exits by the pass.

    Wrong versions caught: a step whose scope module is not deployed (it crashes or answers an
    error); whole_suite missing from the printed answer; a scoped pass that exits non-zero.
    """
    layout = Path(shared_reference_layout)
    root, store = A.workspace(tmp_path)
    proc = W.S.run_step(layout, W.ac_request(root, store))
    answer = W.S.one_object(proc)
    assert answer["outcome"] == "passed", answer
    assert answer["scope"]["kind"] == "ac_ids", answer["scope"]
    assert answer["whole_suite"] is False, answer
    assert proc.returncode == W.S.EXIT_STATUS["passed"], proc.stderr
