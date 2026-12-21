"""TQ-700e-1 reachability: the DEPLOYED run_tests.py answers an empty selection."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_answers_error_for_an_empty_selection_and_exits_non_zero(
        shared_reference_layout, tmp_path):
    # covers: TQ-700e-1
    # angle: reachability
    """Run the deployed copy as a subprocess; its outcome is read from stdout and the status."""
    root = S.make_project(tmp_path / "proj", {"test_empty.py": S.NO_TESTS})
    proc = S.run_step(shared_reference_layout, S.path_request(root, "tests/test_empty.py"))
    answer = S.one_object(proc)
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "empty_selection", answer
    assert answer["collected"] == 0
    assert proc.returncode == S.EXIT_STATUS["error"]
    assert proc.returncode != 0
