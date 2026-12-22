"""TQ-700c-1 / TQ-700c-1-i: the DEPLOYED ``run_tests.py`` as a command, from the shared layout.

Reachability: the step is started exactly as a caller starts it (subprocess, real argv, the
shared reference build), with a non-strict caller environment, and its printed answer and exit
status are what is asserted.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ac_store"))

import _tq700c1_support as C  # noqa: E402


@pytest.mark.shared_layout_reader
def test_deployed_step_reports_a_masked_failure_as_failed(shared_reference_layout, tmp_path):
    # covers: TQ-700c-1
    # angle: reachability
    """The deployed step, run with the caller's strict unset, prints outcome failed and strict true
    for a not-done AC's failing test, and its exit status (1) is the failed outcome's status."""
    assert C.S.step_script(shared_reference_layout).is_file()
    root, store = C.make_project(tmp_path)
    proc = C.run_step(shared_reference_layout, root, store, None)
    answer = C.S.one_object(proc)
    assert answer["outcome"] == "failed", answer
    assert answer["strict"] is True, answer
    assert proc.returncode == C.S.EXIT_STATUS["failed"], proc.stderr
    assert C.by_function(answer)["test_fails"]["outcome"] == "failed"


@pytest.mark.shared_layout_reader
def test_step_cli_refuses_no_strict_from_the_deployed_layout(shared_reference_layout, tmp_path):
    # covers: TQ-700c-1-i
    # angle: reachability
    """The deployed step given --no-strict prints request_invalid with exit_code null and exits 2;
    the fixture test never ran."""
    root, store = C.make_project(tmp_path, observer=True)
    proc = C.run_step(shared_reference_layout, root, store, None, extra=["--no-strict"])
    answer = C.S.one_object(proc)
    assert answer["outcome"] == "error", answer
    assert answer["reason"] == "request_invalid", answer
    assert answer["exit_code"] is None, answer
    assert proc.returncode == C.S.EXIT_STATUS["error"], proc.stderr
    assert C.observed(root) is None
