"""
MODULE: tests.kernel.integration.run_wait.test_dk_900e_3_decision_runs
GOAL: Tests that `wait` and `result` say about a run what `status` says about it, and refuse an
    unknown run as `status` does.
BUSINESS CONTEXT: DK-900e-3, DK-900e-5. Two commands that describe one run differently make the
    session ask a third time.
ARCHITECTURE: Recorded decision runs (run_list._runs); the command surface runs in this process.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from kernel.persistence.run_store import FileRunStore
from tests.kernel.integration.run_list._runs import (
    APPROVAL_ID,
    STOP_REASON,
    STOPPED,
    SUMMARY_ID,
    WAITING_AGENT,
    WAITING_RESEARCHED,
    agent_run,
    event,
    record,
    report,
    researched_run,
    started_event,
    stopped_run,
)
from tests.kernel.integration.run_wait._support import DONE, Project
from tests.kernel.run_list_support import call, ok

NO_COMMAND = {"terminal": None, "atlas": None, "reason": {
    "code": "no_terminal_answer_command",
    "text": "This install has no terminal answer command."}}


def _failed_run(log_root: Path) -> FileRunStore:
    """Stored as failed with a recorded end reason and no `failure`."""
    store = record(log_root, STOPPED, "failed", run_kind="decision", end_reason=STOP_REASON)
    started_event(store, STOPPED)
    event(store, STOPPED, 1, "run.finished", 3, "failed")
    return store


def _older_blocked_run(log_root: Path) -> FileRunStore:
    """Blocked with no stored end reason: status derives or words the reason itself."""
    store = record(log_root, STOPPED, "blocked", run_kind="decision")
    started_event(store, STOPPED)
    event(store, STOPPED, 1, "run.finished", 3, "blocked")
    report(log_root, STOPPED, "blocked", [f"no_capability: {STOP_REASON['text']}"])
    return store


@pytest.mark.parametrize("make", [stopped_run, _failed_run, _older_blocked_run],
                         ids=["blocked", "failed", "no_stored_reason"])
def test_wait_and_result_carry_the_reason_status_shows_for_a_stopped_decision_run(
    plant: Project, capsys: pytest.CaptureFixture[str], make: Callable[[Path], FileRunStore],
):
    # covers: DK-900e-3
    # covers: DK-900e-5
    # angle: criterion
    make(plant.log_root)
    shown = ok(["status", STOPPED], plant.install, capsys)
    assert shown["status"] == "failed" and shown["failure"] is None
    assert shown["reason"]["text"]
    wake = ok(["wait", STOPPED], plant.install, capsys)
    result = ok(["result", STOPPED], plant.install, capsys)
    assert (wake["status"], result["outcome"]) == ("failed", "failed")
    assert wake.get("reason") == shown["reason"]
    assert result.get("reason") == shown["reason"]


def test_wake_up_of_a_decision_run_asking_the_person_names_the_question_and_no_command(
    plant: Project, capsys: pytest.CaptureFixture[str],
):
    # covers: DK-900e-3
    # angle: criterion
    researched_run(plant.log_root)
    wake = ok(["wait", WAITING_RESEARCHED], plant.install, capsys)
    assert wake["status"] == "waiting_human"
    assert wake["pending_interactions"] == [
        {"interaction_id": APPROVAL_ID, "addressee": "person"}]
    assert wake["where_to_answer"] == NO_COMMAND
    assert wake.get("reason") is None  # an open question is not an unanswered stop


def test_wake_up_of_a_decision_run_wanting_host_work_names_the_agent_session(
    plant: Project, capsys: pytest.CaptureFixture[str],
):
    # covers: DK-900e-3
    # angle: discrimination
    agent_run(plant.log_root)
    shown = ok(["status", WAITING_AGENT], plant.install, capsys)
    assert shown["pending_interactions"][0]["party"] == "agent_session"
    wake = ok(["wait", WAITING_AGENT], plant.install, capsys)
    assert (wake["status"], wake["where_to_answer"]) == ("waiting_host", None)
    assert wake["pending_interactions"] == [
        {"interaction_id": SUMMARY_ID, "addressee": "agent_session"}]


def test_result_of_a_decision_run_has_null_steps_as_status_does(
    plant: Project, capsys: pytest.CaptureFixture[str],
):
    # covers: DK-900e-5
    # angle: discrimination
    researched_run(plant.log_root)
    plant.run(DONE)  # control: a route run without a step record has an empty list
    assert ok(["status", WAITING_RESEARCHED], plant.install, capsys)["steps"] is None
    assert ok(["result", WAITING_RESEARCHED], plant.install, capsys)["steps"] is None
    assert ok(["result", DONE], plant.install, capsys)["steps"] == []


@pytest.mark.parametrize("command", ["wait", "result"])
def test_unknown_run_id_is_refused_as_run_not_found(
    plant: Project, capsys: pytest.CaptureFixture[str], command: str,
):
    # covers: DK-900e-3
    # covers: DK-900e-5
    # angle: failure
    plant.run(DONE)
    code, refused, _ = call([command, "gr-plan-9999"], plant.install, capsys)
    assert (code, refused["reason"]["code"]) == (2, "run_not_found")


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-25 [test-writer]: Review findings on what wait and result say of a run.
#   (#DK-900e-3) (#DK-900e-5)
# ====================================================================
