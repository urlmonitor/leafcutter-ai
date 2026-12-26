"""
MODULE: tests.kernel.integration.run_wait.test_dk_900e_3_wait
GOAL: Red-first tests of DK-900e-3: the one wake-up of a waiting agent session.
BUSINESS CONTEXT: A session polling a run awake costs a model turn per step; one blocking wait
    must end only when the run needs someone or stops, and say so once.
ARCHITECTURE: Each wait is its own process over recorded runs (see _support).
"""

from __future__ import annotations

import pytest

from kernel.contracts.base import new_id
from kernel.contracts.capability import Usage
from kernel.contracts.enums import RunStatus
from kernel.graphs import run_control
from kernel.persistence.base import StepRun
from tests.kernel.integration.run_list._runs import ANSWERED, answered_run
from tests.kernel.integration.run_wait._support import (
    HOST_ID,
    PLAN,
    QID,
    Project,
    failure,
)
from tests.kernel.run_list_support import snapshot, strings, write_step

TERMINAL = {"terminal": {"command": "leafcutter answer"}, "atlas": None, "reason": None}
NO_COMMAND = {"terminal": None, "atlas": None, "reason": {
    "code": "no_terminal_answer_command",
    "text": "This install has no terminal answer command."}}


def _keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value).union(*(_keys(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(_keys(v) for v in value))
    return set()


def _pending(wake: dict) -> list[tuple[str, str]]:
    return [(p["interaction_id"], p["addressee"]) for p in wake["pending_interactions"]]


def test_wake_up_carries_run_id_state_and_question_id_but_no_answer_command(plant: Project):
    # covers: DK-900e-3
    # angle: criterion
    plant.run(PLAN)
    wait = plant.start("wait", PLAN)
    wait.read_at(PLAN, 0)
    write_step(plant.log_root, PLAN, "assemble_context", "passed")
    plant.pause(PLAN)
    wake = wait.answer()
    assert (wake["run_id"], wake["status"]) == (PLAN, "waiting_human")
    assert _pending(wake) == [(QID, "person")]
    assert wake["where_to_answer"] == TERMINAL  # today's install: answer, and no Atlas
    # nothing a session could answer with: `submit` needs the revision, `answer` a choice
    assert not _keys(wake) & {"choices", "state_revision", "proof", "channel"}
    assert not [text for text in strings(wake) if "submit" in text]


def test_no_wake_up_for_the_step_that_finished_before_the_pause(plant: Project):
    # covers: DK-900e-3
    # angle: criterion
    plant.run(PLAN)
    wait = plant.start("wait", PLAN)
    wait.read_at(PLAN, 0)
    write_step(plant.log_root, PLAN, "assemble_context", "passed")
    # a higher state_revision is an accepted change, not a stop
    wait.read_at(PLAN, plant.change(PLAN))
    wait.read_at(PLAN, plant.change(PLAN))
    assert wait.output() == ""
    plant.ask_host(PLAN)
    wake = wait.answer()
    assert (wake["run_id"], wake["status"]) == (PLAN, "waiting_host")
    assert [p["interaction_id"] for p in wake["pending_interactions"]] == [HOST_ID]
    assert wake.get("where_to_answer") is None

    # an answered decision run is still stored as waiting_human but is running
    answered_run(plant.log_root)
    wait = plant.start("wait", ANSWERED)
    wait.read_at(ANSWERED, 0)
    wait.read_at(ANSWERED, plant.change(ANSWERED))
    wait.read_at(ANSWERED, plant.change(ANSWERED))
    assert wait.output() == ""
    plant.change(ANSWERED, status=RunStatus.CANCELLED)
    assert wait.answer()["status"] == "cancelled"


def test_no_model_call_between_start_and_wake_up(plant: Project):
    # covers: DK-900e-3
    # angle: criterion
    plant.run(PLAN)
    plant.store.append_step_run(PLAN, StepRun(
        id=new_id("inv"), node_id="assemble_context", node_kind="model", model_called=True,
        context_tokens=900, state_keys_read=[], outcome="completed",
        usage=[Usage(provider="native", input_tokens=900, output_tokens=50)]))
    steps = plant.store.run_dir(PLAN) / "assemble_context"
    before = snapshot(steps)
    wait = plant.start("wait", PLAN)
    wait.read_at(PLAN, 0)
    plant.pause(PLAN)
    assert wait.answer()["status"] == "waiting_human"
    seen = wait.report()
    assert [c for c in seen["spawned"] if "sink_resolution.py" not in c] == []
    assert seen["network"] == [] and seen["langgraph_loaded"] is False
    assert snapshot(steps) == before
    assert len(plant.store.read_step_runs(PLAN)) == 1


@pytest.mark.parametrize(("status", "restartable", "code"), [
    (RunStatus.COMPLETED, None, "completed"), (RunStatus.CANCELLED, None, "cancelled"),
    (RunStatus.FAILED, False, "failed"), (RunStatus.FAILED, True, "failed"),
])
def test_completed_failed_and_cancelled_runs_wake_the_waiting_session_exactly_once(
    plant: Project, status, restartable, code,
):
    # covers: DK-900e-3
    # angle: criterion
    plant.run(PLAN)
    wait = plant.start("wait", PLAN)
    wait.read_at(PLAN, 0)
    stop = {} if restartable is None else {"failure": failure(restartable)}
    plant.change(PLAN, status=status, **stop)
    wake = wait.answer()  # one object and the process is gone: it cannot wake twice
    assert (wake["run_id"], wake["status"]) == (PLAN, code)
    assert wake.get("where_to_answer") is None


@pytest.mark.parametrize("resume_in_table", [True, False], ids=["with_resume", "today"])
def test_restartable_failed_stop_wakes_the_session_as_resumable_with_the_resume_command(
    plant: Project, resume_in_table,
):
    # covers: DK-900e-3
    # angle: discrimination
    table = {"resume": resume_in_table, "answer": False}
    for run_id, restartable in ((PLAN, True), ("gr-build-0311", False)):
        plant.run(run_id, RunStatus.FAILED,
                  failure=failure(restartable).model_dump(mode="json"))
        wake = plant.start("wait", run_id, setup={"commands": table}).answer()
        assert (wake["run_id"], wake["status"]) == (run_id, "failed")
        block = wake["failure"]
        assert block["restartable"] is restartable
        assert block["code"] == ("provider_unavailable" if restartable else "step_failed")
        expected = f"leafcutter resume {run_id}" if restartable and resume_in_table else None
        assert block["resume_command"] == expected
        assert not wake.get("ended")
        named = [t for t in strings(wake) if "leafcutter resume" in t]
        assert named == ([expected] if expected else [])
        assert not [t for t in strings(wake) if "leafcutter answer" in t]


@pytest.mark.parametrize("fact", [True, False, None], ids=["can", "cannot", "absent"])
@pytest.mark.parametrize("answer_in_table", [True, False], ids=["answer", "no_answer"])
def test_wake_up_names_atlas_as_an_answer_place_only_when_the_install_can_take_the_answer(
    plant: Project, answer_in_table, fact, monkeypatch,
):
    # covers: DK-900e-3
    # angle: discrimination
    plant.run(PLAN)
    plant.pause(PLAN)
    setup: dict = {"commands": {"answer": answer_in_table}}
    if fact is not None:
        setup["atlas"] = fact
        monkeypatch.setattr(run_control, "atlas_can_answer", lambda *_: fact)
    if not answer_in_table:
        monkeypatch.delitem(run_control.COMMANDS, "answer")
    wake = plant.start("wait", PLAN, setup=setup).answer()
    block = wake["where_to_answer"]
    assert block == run_control.where_to_answer(plant.install, PLAN)  # the one function
    if not answer_in_table:
        assert block == NO_COMMAND
    elif fact:
        assert block["terminal"] == TERMINAL["terminal"] and block["reason"] is None
        assert PLAN in block["atlas"]["how_to_open"]
    else:
        assert block == TERMINAL


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [test-writer]: Red-first tests of the wait. (#DK-900e-3)
# ====================================================================
