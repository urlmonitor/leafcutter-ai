"""TQ-700d-1 reachability: the DEPLOYED run_tests.py runs tests under the workspace interpreter."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700d1_support as D  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_runs_tests_under_the_workspace_interpreter(shared_reference_layout, tmp_path):
    # covers: TQ-700d-1
    # angle: reachability
    """Run the deployed copy as a command; the printed answer and the exit status are what a
    caller reads, and both must reflect a run under the workspace .venv."""
    root = D.make_workspace(tmp_path / "ws")
    venv_python = D.make_venv(root)
    proc = D.run(shared_reference_layout, D.step_args(root), launcher=D.other_launcher())
    answer = S.one_object(proc)
    assert answer["interpreter"]["path"] == str(venv_python), answer["interpreter"]
    assert answer["interpreter"]["version"] == D.version_of(str(venv_python))
    assert answer["interpreter_source"] == "venv"
    assert answer["outcome"] == "passed"
    assert proc.returncode == S.EXIT_STATUS["passed"]
    assert D.reported(root) == str(venv_python)
