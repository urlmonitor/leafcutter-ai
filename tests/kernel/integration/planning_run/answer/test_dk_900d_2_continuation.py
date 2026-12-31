"""DK-900d-2: the person approves at the business-analyst gate and the same run goes on.

One run is approved once for the whole module; each test reads another fact of what it left.
"""

from __future__ import annotations

import json
import os
import sqlite3
from dataclasses import dataclass
from typing import Any

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.answer import _support as ans

pytestmark = pytest.mark.shared_layout_reader


@dataclass
class Approved:
    """A run approved at the business-analyst gate, with what it held while it waited."""

    run: ans.Waiting
    steps_before: list[str]
    calls_before: int
    paused_interaction: dict[str, Any]
    answer: tuple[int, dict[str, Any]]
    calls_at_approval: int
    status: str

    def check(self) -> ans.Waiting:
        code, answer = self.answer
        assert (code, answer.get("accepted")) == (0, True), answer
        assert self.status == "waiting_human", self.run.record().failure
        return self.run

    def new_steps(self) -> list[str]:
        return self.check().node_ids()[len(self.steps_before):]


_CACHE: dict[str, Approved] = {}


@pytest.fixture
def approved(install, tmp_path_factory) -> Approved:
    if "ba" not in _CACHE:
        base = tmp_path_factory.mktemp("approved-ba")
        own = ans.private_install(install, base)
        with pytest.MonkeyPatch.context() as patch:
            run = ans.waiting_at(own, base, patch, "ba")
            steps = run.node_ids()
            calls = len(run.project.calls)
            packet = run.run_dir() / "interactions" / f"{run.interaction_id}.json"
            paused = json.loads(packet.read_text(encoding="utf-8"))
            answer = run.submit({"choice_id": "approve"}, channel="atlas")
            at_approval = len(run.project.calls)
            status = run.settled() if answer[0] == 0 else run.record().status.value
            _CACHE["ba"] = Approved(run, steps, calls, paused, answer, at_approval, status)
    return _CACHE["ba"]


def test_approval_saves_the_drafted_records_through_the_shared_commit_step_before_the_it_po(
        approved):
    # covers: DK-900d-2
    # angle: criterion
    run = approved.check()

    commits = run.project.commits()
    (call,) = run.worker_calls()
    assert call["assignment"]["role"] == "it-po"
    assert (len(commits), call["commits_before"]) == (3, 3), "mock data, PO, BA; then the IT PO"
    assert sorted(commits[-1]["paths"]) == sorted(run.outcome.gate.paths)


def test_it_po_runs_in_the_same_run_and_thread_with_no_new_session(approved):
    # covers: DK-900d-2
    # covers: DK-900f-1
    # angle: criterion
    run = approved.check()

    assert run.project.store().list_run_dirs() == [run.run_id]
    database = sqlite3.connect(run.run_dir() / "checkpoints.sqlite")
    try:
        threads = database.execute("SELECT DISTINCT thread_id FROM checkpoints").fetchall()
    finally:
        database.close()
    assert threads == [(run.run_id,)]
    (call,) = run.worker_calls()
    assert call["pid"] != os.getpid(), "the run goes on in its own process"
    assert approved.answer[1]["channel"] == run.entry()["channel"] == "atlas"


def test_no_step_before_the_gate_runs_again_after_approval(approved):
    # covers: DK-900d-2
    # angle: criterion
    assert approved.new_steps() == [
        "gate_ba", "save_ba", "author_itpo", "check_itpo", "open_gate_itpo"]
    assert len(approved.check().worker_calls()) == 1


def test_it_po_context_comes_from_saved_records_and_references_not_the_ba_conversation(
        approved):
    # covers: DK-900d-2
    # angle: criterion
    run = approved.check()

    (step,) = [s for s in run.project.steps(run.run_id) if s.node_id == "author_itpo"]
    keys = set(step.state_keys_read)
    assert {"request", "classification", "saved_artifacts", "file_proposals"} == keys
    handoff = run.worker_calls()[0]["assignment"]["handoff"]
    assert handoff["from_role"] == "business-analyst"
    assert {record["id"] for record in handoff["records"]} == {"UXP-1000a-1", "UXP-1000a-1-i"}


def test_no_model_call_between_the_pause_and_the_approval(approved):
    # covers: DK-900d-2
    # angle: criterion
    steps = approved.new_steps()

    assert approved.calls_at_approval == approved.calls_before, "answering called no model"
    records = approved.check().project.steps(approved.run.run_id)[len(approved.steps_before):]
    called = [s.node_id for s in records if s.model_called]
    assert called == ["author_itpo"] and steps.index("save_ba") < steps.index("author_itpo")


def test_pause_and_approval_leave_interaction_and_submission_files_in_the_run_directory(
        approved):
    # covers: DK-900d-2
    # angle: real_artifact
    run = approved.check()

    assert approved.paused_interaction["packet"]["id"] == run.interaction_id
    entry = run.entry()
    assert entry["submission"]["response"]["choice_id"] == "approve"
    assert entry["submission"]["actor"]["kind"] == "human"


def test_planning_graph_is_driven_through_its_public_entry_with_the_scripted_provider(waiting):
    # covers: DK-900d-2
    # covers: DK-900f-1
    # angle: reachability
    """The person types the approval at `leafcutter answer`; the run goes on by itself."""
    run = waiting("mockdata")

    run.type_at_terminal("approve")

    assert run.settled() == "waiting_human", run.record().failure
    assert run.entry()["channel"] == "terminal"
    assert [c["assignment"]["role"] for c in run.worker_calls()] == ["product-owner"]
    assert [c["paths"] for c in run.project.commits()] == [[sup.MOCK_DATA_FILE]]
    assert run.node_ids()[-1] == "open_gate_po"


def test_approving_the_final_gate_with_a_priority_completes_the_run_with_that_priority(waiting):
    # covers: DK-900d-2
    # covers: DK-900f-1
    # angle: criterion
    run = waiting("test_design")

    run.type_at_terminal("approve -- priority: critical")

    assert run.settled() == "completed", run.record().failure
    for ac_id in ("UXP-1000a-1", "UXP-1000a-1-i"):
        stored = run.project.stored(ac_id)
        assert (stored["readiness"], stored["priority"]) == ("approved", "critical")
    assert run.project.store_changes() == ""
