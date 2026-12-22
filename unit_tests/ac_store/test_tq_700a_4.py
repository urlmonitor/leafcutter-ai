"""TQ-700a-4: the test-run step keeps the suite's own worker and default-deselection settings.

Each test drives the DEPLOYED run_tests.py (shared reference layout) as a subprocess against a
throwaway suite whose own pytest.ini runs two xdist workers and deselects manual tests.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700a4_support as A  # noqa: E402
import _tq700g1_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
@pytest.mark.parametrize("kind", ["full", "paths"])
def test_both_requests_run_under_the_suites_own_worker_setting(shared_reference_layout, tmp_path, kind):
    # covers: TQ-700a-4
    # angle: criterion
    """Wrong version caught: a step that forces a single process (-n0 / -p no:xdist) reports ''."""
    root = A.make_suite(tmp_path / "suite")
    answer = S.one_object(S.run_step(shared_reference_layout, A.requests(root)[kind]))
    assert answer["outcome"] == "passed", answer
    name = A.worker_name(root)
    assert name is not None, ("the fixture test never ran", answer)
    assert name.startswith("gw") and name[2:].isdigit(), (kind, name)


@pytest.mark.shared_layout_reader
@pytest.mark.parametrize("kind", ["full", "paths"])
def test_no_manual_test_runs_in_either_request(shared_reference_layout, tmp_path, kind):
    # covers: TQ-700a-4
    # angle: criterion
    """Wrong version caught: a step that clears the default deselection runs the manual sentinel."""
    root = A.make_suite(tmp_path / "suite")
    answer = S.one_object(S.run_step(shared_reference_layout, A.requests(root)[kind]))
    assert A.worker_name(root) is not None, ("the control test never ran", answer)
    assert not A.manual_ran(root), (kind, "the manual test ran")
    assert not any("test_manual_sentinel" in t["nodeid"] and t["outcome"] == "passed"
                   for t in answer["tests"]), answer["tests"]


@pytest.mark.shared_layout_reader
@pytest.mark.parametrize("kind", ["full", "paths"])
def test_answer_command_carries_no_step_added_worker_or_deselection_option(
        shared_reference_layout, tmp_path, kind):
    # covers: TQ-700a-4
    # angle: criterion
    """Wrong version caught: -n, -p no:xdist, -m or --deselect appended to the started command."""
    root = A.make_suite(tmp_path / "suite")
    answer = S.one_object(S.run_step(shared_reference_layout, A.requests(root)[kind]))
    command = answer["command"]
    assert isinstance(command, list) and command, answer
    assert "pytest" in command, command
    assert A.step_added_override(command) == [], command
    # control: the checker itself flags a command that does carry an override
    assert A.step_added_override([*command, "-n", "0"]) == ["-n"]
    assert A.step_added_override([*command, "-p", "no:xdist"]) == ["-p no:xdist"]
