"""
MODULE: tests.kernel.integration.run_wait.test_dk_900e_3_i_wait_at_once
GOAL: Red-first tests of DK-900e-3-i: a wait on a run that already stopped returns at once.
BUSINESS CONTEXT: A wait that only reports later changes loses the wake-up and brings polling
    back.
ARCHITECTURE: The records do not change while the wait runs, so returning at all proves the
    check on entry; one case pauses the run right after the wait's first read.
"""

from __future__ import annotations

from kernel.contracts.enums import RunStatus
from tests.kernel.integration.run_wait._support import DONE, PLAN, QID, Project


def _pending(wake: dict) -> list[str]:
    return [p["interaction_id"] for p in wake["pending_interactions"]]


def test_wait_on_a_run_already_waiting_returns_at_once_with_the_question(plant: Project):
    # covers: DK-900e-3-i
    # angle: criterion
    plant.run(PLAN)
    plant.pause(PLAN)
    wake = plant.start("wait", PLAN).answer()
    assert (wake["run_id"], wake["status"], _pending(wake)) == (PLAN, "waiting_human", [QID])

    # no lost wake-up: the run pauses between the wait's first read and its next look
    late = "gr-plan-0204"
    plant.run(late)
    wait = plant.start("wait", late, setup={
        "pause_after_first_read": {"run_id": late, "question_id": QID}})
    wake = wait.answer()
    assert wait.report()["pause_applied"] is True
    assert (wake["run_id"], wake["status"], _pending(wake)) == (late, "waiting_human", [QID])


def test_wait_leaves_no_process_watcher_or_lock_behind(plant: Project):
    # covers: DK-900e-3-i
    # angle: criterion
    plant.run(DONE, RunStatus.COMPLETED)
    plant.run(PLAN)
    plant.pause(PLAN)
    for run_id, status in ((DONE, "completed"), (PLAN, "waiting_human")):
        wait = plant.start("wait", run_id)
        assert wait.answer()["status"] == status
        seen = wait.report()
        assert seen["threads"] == [] and seen["children_running"] == []
        plant.change(run_id)  # no lock is left that delays the run's own writes
        folder = plant.store.run_dir(run_id)
        folder.rename(folder.with_name("moved")).rename(folder)  # no handle is left open


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [test-writer]: Red-first tests of the wait on entry. (#DK-900e-3-i)
# ====================================================================
