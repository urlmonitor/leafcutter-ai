"""TQ-700d-2 reachability: the DEPLOYED run_tests.py refuses a project its interpreter cannot load."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700d1_support as D  # noqa: E402
import _tq700d2_support as P  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_refuses_a_project_its_interpreter_cannot_load(
        shared_reference_layout, tmp_path):
    # covers: TQ-700d-2
    # angle: reachability
    """Run the deployed copy as a command; stdout and the exit status are what a caller reads."""
    root = P.make_project_with_package(tmp_path / "ws")
    D.make_venv(root)
    proc = D.run(shared_reference_layout, S.path_request(root, P.TEST_REL))
    answer = S.one_object(proc)
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "project_package_not_importable", answer
    assert proc.returncode == S.EXIT_STATUS["error"]
    assert proc.returncode != 0
