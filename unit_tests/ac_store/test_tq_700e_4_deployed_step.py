"""TQ-700e-4 reachability: the DEPLOYED run_tests.py prints kinds read from the run."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700e4_support as T  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_prints_kinds_read_from_the_run(shared_reference_layout, tmp_path):
    # covers: TQ-700e-4
    # angle: reachability
    """Run the deployed copy as a subprocess; stdout names assertion, absence and not-run kinds."""
    proc = S.run_step(shared_reference_layout, T.kinds_request(tmp_path))
    answer = S.one_object(proc)
    assert answer["outcome"] == "failed", answer
    assert proc.returncode == S.EXIT_STATUS["failed"], proc.returncode
    assert T.one_entry(answer, "test_assert_after_code_ran")["kind"] == "assertion", answer
    assert T.one_entry(answer, "test_asserts_the_new_total")["kind"] == "absence", answer
    assert T.one_entry(answer, "test_skipped")["kind"] == "not-run", answer
    assert T.one_entry(answer, "test_passes").get("kind") is None, answer
