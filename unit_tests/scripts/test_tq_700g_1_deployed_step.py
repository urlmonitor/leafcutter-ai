"""TQ-700g-1 reachability: the DEPLOYED run_tests.py prints one object and exits by outcome."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_prints_one_object_and_exits_by_its_outcome(
        shared_reference_layout, tmp_path):
    # covers: TQ-700g-1
    # angle: reachability
    """Run the deployed copy as a subprocess; stdout is one object, the status follows outcome."""
    for kind in ("passed", "failed", "error"):
        args, expected = S.request_for(kind, tmp_path / kind)
        proc = S.run_step(shared_reference_layout, args)
        answer = S.one_object(proc)
        assert answer["outcome"] == expected, (kind, answer)
        assert proc.returncode == S.EXIT_STATUS[expected], (kind, proc.returncode)
