"""TQ-700g-2 reachability: the DEPLOYED run_tests.py prints the eight fields of each entry."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700g2_support as G  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_prints_the_per_test_entry_fields(shared_reference_layout, tmp_path):
    # covers: TQ-700g-2
    # angle: reachability
    """Run the deployed copy as a subprocess; every printed entry holds the eight fields."""
    root = G.project(tmp_path, "test_fx.py", G.FX_FAILING)
    answer, proc = G.run(shared_reference_layout, root, "tests/test_fx.py")
    assert proc.returncode == 1, proc.returncode
    tests = G.tests_of(answer)
    assert len(tests) == 4, tests
    for entry in tests:
        assert all(f in entry for f in G.EIGHT_FIELDS), entry
    failed = G.by_function(answer, "t_fail")[0]
    assert "assert 1 == 2" in failed["message"], failed
    assert failed.get("traceback_tail") and failed.get("rerun_command"), failed
