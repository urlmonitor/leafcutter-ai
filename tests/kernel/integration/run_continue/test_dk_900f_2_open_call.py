"""DK-900f-2: the record of a model call that never answered is not a saved step."""

from __future__ import annotations

import pytest

from kernel.graphs import runtime
from tests.kernel.integration.run_continue import _support as sup

pytestmark = pytest.mark.shared_layout_reader


def _outcomes(run: sup.Run, node: str) -> list[str]:
    steps = run.project.store().read_step_runs(run.run_id)
    return [step.outcome for step in steps if step.node_id == node]


def test_a_process_killed_during_a_model_call_asks_that_role_again(build_run):
    # covers: DK-900f-2
    # angle: seam
    run = build_run("calling:python-coder")
    run.kill()
    assert _outcomes(run, "implement") == ["call_started"], run.nodes()
    dead = run.status()
    assert [step["node_id"] for step in dead["steps"]] == sup.FIRST_FOUR[:-1], dead["steps"]
    assert (dead["process_alive"], dead["can_continue"]) == (False, True), dead
    run.hold_at(None)

    run.resume()

    assert run.settled() == "waiting_host", (run.record().failure, run.log())
    assert run.roles().count("python-coder") == 1, "the killed call is asked again"
    assert _outcomes(run, "implement") == ["call_started", "completed"], run.nodes()
    total = runtime.run_usage(run.project.store(), run.run_id)
    assert total["unknown_usage_steps"] == 1, total
    assert total["calls"] == len(run.calls()) + 1, (total, run.roles())
