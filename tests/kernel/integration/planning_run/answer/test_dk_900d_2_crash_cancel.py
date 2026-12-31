"""DK-900d-2: a cancel at a gate, and a run whose process died after the answer was recorded."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.answer import _support as ans

pytestmark = pytest.mark.shared_layout_reader


def test_cancel_at_a_gate_ends_the_run_by_the_persons_choice_and_keeps_the_drafts(waiting):
    # covers: DK-900d-2
    # covers: DK-900f-1
    # angle: criterion
    run = waiting("po")
    drafts = sorted(p for p in Path(run.outcome.gate.draft_dir).rglob("*") if p.is_file())
    assert drafts

    run.type_at_terminal("cancel")

    assert run.settled() == "cancelled", run.record().failure
    assert run.entry()["channel"] == "terminal"
    assert run.entry()["submission"]["response"] == {"choice_id": "cancel"}
    assert all(path.is_file() for path in drafts)
    assert [c["paths"] for c in run.project.commits()] == [[sup.MOCK_DATA_FILE]]
    assert run.worker_calls() == [] and run.project.store_changes() == ""


def test_cancel_is_taken_in_a_workspace_that_could_not_take_an_approval(waiting):
    # covers: DK-900d-2
    # angle: discrimination
    run = waiting("mockdata")
    sup.git(run.project.workspace, "checkout", "-q", "-b", "somewhere-else")

    run.accepted({"choice_id": "cancel"})

    assert run.settled() == "cancelled", run.record().failure
    assert run.project.commits() == []


def test_a_continued_run_picks_up_the_answer_recorded_before_its_process_died(waiting):
    # covers: DK-900d-2
    # angle: failure
    run = waiting("mockdata")
    graph = sup.graph()
    with pytest.raises(graph.PlanningRefused):  # without an answer it still waits for one
        graph.continue_planning_run(run.run_id, install_root=run.project.install)
    steps = run.node_ids()
    run.accepted({"choice_id": "approve"}, worker=ans.DEAD_WORKER)
    recorded = run.ledger().read_bytes()
    assert run.record().status.value == "running" and run.node_ids() == steps

    outcome = graph.continue_planning_run(run.run_id, install_root=run.project.install)

    assert (outcome.status, outcome.gate.gate_id) == ("waiting_human", "gate_po")
    assert run.ledger().read_bytes() == recorded
    assert run.project.roles()[-1] == "product-owner" and len(run.project.roles()) == 4
    assert [c["paths"] for c in run.project.commits()] == [[sup.MOCK_DATA_FILE]]


def test_resume_takes_the_runs_lock_and_never_writes_the_ledger_again(waiting):
    # covers: DK-900d-2
    # covers: DK-900f-1
    # angle: seam
    """``resume`` gets what the worker hands it: the recorded submission, run already running."""
    run = waiting("mockdata")
    run.accepted({"choice_id": "approve"}, worker=ans.DEAD_WORKER)
    from kernel.graphs.planning.answer import resume
    from kernel.persistence.fsutil import file_lock

    store = run.project.store()
    handed = store.get_submission(
        run.run_id, run.interaction_id).submission.model_dump(mode="json")
    recorded, steps = run.ledger().read_bytes(), run.node_ids()
    with file_lock(run.run_dir() / "drive.lock"), pytest.raises(ValueError):
        resume(run.run_id, handed, install_root=run.project.install)
    assert run.node_ids() == steps and run.project.commits() == []

    resume(run.run_id, handed, install_root=run.project.install)

    assert run.record().status.value == "waiting_human", run.record().failure
    assert run.node_ids()[-1] == "open_gate_po"
    assert run.ledger().read_bytes() == recorded
