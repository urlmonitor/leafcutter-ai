"""Red-first test of DK-900e-5 through the installed launcher of a consumer built outside the
source tree. The usage breakdown and the baseline comparison are DK-900c-2 / -3, not built."""

from __future__ import annotations

import json

import pytest

from kernel.contracts.enums import RunStatus
from tests.kernel.integration.run_wait.test_dk_900e_5_result import DONE, STEPS, write_build
from tests.kernel.run_list_support import write_run
from unit_tests.standalone_agent.run_list._run_list_install import declared_log_root, launch

pytestmark = pytest.mark.shared_layout_mutator


def test_result_assembles_steps_usage_and_baseline_comparison(deployed, tmp_path):
    # covers: DK-900e-5
    # angle: reachability
    """Outcome and the sixteen steps only. The name is the test_spec's: the per-step usage
    breakdown and run total (DK-900c-2) and the baseline comparison (DK-900c-3) wait for
    DK-900c, and their assertions belong in this test."""
    with declared_log_root(deployed, tmp_path / "durable" / "logs") as log_root:
        write_build(write_run(log_root, DONE, RunStatus.COMPLETED))
        done = launch(deployed, ["result", DONE], tmp_path)
    assert done.returncode == 0, (done.stdout, done.stderr)
    answer = json.loads(done.stdout)
    assert (answer["run_id"], answer["outcome"]) == (DONE, "completed")
    assert [(s["node_id"], s["outcome"]) for s in answer["steps"]] == [
        (node, outcome) for node, outcome, _ in STEPS]
