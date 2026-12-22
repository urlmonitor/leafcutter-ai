"""TQ-700a-4 reachability: the DEPLOYED run_tests.py keeps the suite's own worker settings."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700a4_support as A  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_keeps_the_suites_worker_settings(shared_reference_layout, tmp_path):
    # covers: TQ-700a-4
    # angle: reachability
    """Run the deployed step as a subprocess in both requests; the printed answer is consumed:
    outcome passed, exit status 0, and the fixture test saw a gw worker name."""
    for kind, args_for in (("full", A.full_args), ("paths", A.path_args)):
        root = A.make_suite(tmp_path / kind)
        proc = S.run_step(shared_reference_layout, args_for(root))
        answer = S.one_object(proc)
        assert answer["outcome"] == "passed", (kind, answer)
        assert proc.returncode == S.EXIT_STATUS["passed"], (kind, proc.returncode)
        name = A.worker_name(root)
        assert name and name.startswith("gw"), (kind, name)
        assert not A.manual_ran(root), kind
        assert A.step_added_override(answer["command"]) == [], answer["command"]
