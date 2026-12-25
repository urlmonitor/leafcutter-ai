"""DK-900d-2: a failed continuation, the final gate's question and a forced covered request."""

from __future__ import annotations

import json
import subprocess

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.answer import _support as ans

pytestmark = pytest.mark.shared_layout_reader


def test_a_failed_continuation_stays_restartable_and_continue_applies_the_recorded_answer(
        waiting):
    # covers: DK-900d-2
    # angle: failure
    """The checkpoint cannot be read when the continuation starts, so resume() raises."""
    run = waiting("mockdata")
    run.accepted({"choice_id": "approve"}, worker=ans.DEAD_WORKER)
    checkpoint = run.run_dir() / "checkpoints.sqlite"
    intact = checkpoint.read_bytes()
    checkpoint.write_bytes(b"not a database, " * 64)
    done = subprocess.run(
        [*run.worker_command(), run.run_id, "--resume", run.interaction_id],
        capture_output=True, check=False, timeout=300)
    checkpoint.write_bytes(intact)
    assert (done.returncode, run.record().status.value) == (1, "failed")
    assert run.record().failure.restartable
    recorded = run.ledger().read_bytes()

    outcome = sup.graph().continue_planning_run(run.run_id, install_root=run.project.install)

    assert (outcome.status, outcome.gate.gate_id) == ("waiting_human", "gate_po")
    assert run.ledger().read_bytes() == recorded


def test_the_final_question_says_what_to_type(waiting):
    # covers: DK-900d-2
    # angle: criterion
    run = waiting("test_design")

    packet = run.run_dir() / "interactions" / f"{run.interaction_id}.json"
    asked = json.loads(packet.read_text(encoding="utf-8"))["packet"]["question"]

    assert "approve -- priority: high" in asked and "another level" in asked


def test_forcing_a_covered_request_at_the_terminal_continues_the_run(waiting, monkeypatch):
    # covers: DK-900d-2
    # angle: criterion
    real = sup.scenario
    monkeypatch.setattr(
        sup, "scenario", lambda project, patch: real(project, patch, route="covered"))
    run = waiting("covered")

    run.type_at_terminal("force")

    assert run.settled() == "waiting_human", run.record().failure
    assert run.node_ids()[-1] == "open_gate_mockdata"
    assert run.entry()["submission"]["response"] == {"choice_id": "force"}
