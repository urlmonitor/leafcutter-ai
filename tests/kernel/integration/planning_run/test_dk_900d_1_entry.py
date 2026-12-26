"""DK-900d-1: the run through the public entry of an installed copy, what it leaves in its run
folder, and what `leafcutter list` and `leafcutter status` show of it."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.run_list_support import ok

pytestmark = pytest.mark.shared_layout_reader


def drive(project, *args: str) -> dict:
    """One command of the installed-copy driver in a fresh, isolated process."""
    command = [sys.executable, "-I", "-B", "-X", "utf8", str(sup.HERE / "_driver.py"),
               str(sup.HERE / "_answers.py"), str(project.install), *args]
    done = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                          cwd=project.workspace.parent, timeout=900)
    assert done.returncode == 0, (done.stdout + done.stderr)[-4000:]
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_planning_graph_is_driven_through_its_public_entry_with_the_scripted_provider(project):
    # covers: DK-900d-1
    # angle: reachability
    """The install's graph, the real run_assignment, every resume in a new process."""
    answered = drive(project, "start", str(project.workspace), sup.RUN_ID,
                     str(project.settings), sup.FLOW)
    gates = []
    while answered["status"] == "waiting_human" and len(gates) < 12:
        gate = answered["gate"]
        gates.append(gate["stage"])
        reply = {"gate_id": gate["gate_id"], "action": "approve"}
        if gate["stage"] == "test_design":
            reply["priority"] = "high"
        answered = drive(project, "resume", sup.RUN_ID, json.dumps(reply))

    assert answered == {"status": "completed", "gate": None}, project.record().failure
    assert gates == list(sup.STAGES)
    assert project.model_steps() == sup.MODEL_STEPS, "a resumed run re-runs no earlier step"
    assert len(project.commits()) == len(sup.STAGES)
    for ac_id in sup.NEW_IDS:
        assert project.stored(ac_id)["component"] == _answers.COMPONENT
    pins = (project.install / "requirements-standalone-graph.txt").read_text(encoding="utf-8")
    assert "langgraph-checkpoint-sqlite==" in pins, "the install must pin the checkpointer"


def test_run_directory_holds_checkpoint_run_record_and_step_runs_after_a_run(project, monkeypatch):
    # covers: DK-900d-1
    # angle: real_artifact
    sup.scenario(project, monkeypatch)
    _, gates = sup.run_to_end(project)

    folder = project.log_root / "runs" / sup.RUN_ID
    assert (folder / "checkpoints.sqlite").stat().st_size > 0
    saved = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    assert (saved["run_kind"], saved["name"], saved["status"]) == (
        "planning", _answers.REQUEST, "completed")
    for name in sup.MODEL_STEPS:
        assert (folder / name / "attempt-1" / "result.json").is_file(), name
    packets = sorted(path.stem for path in (folder / "interactions").glob("*.json"))
    assert packets == sorted(gate.interaction_id for gate in gates)

    project.workspace.rename(project.workspace.parent / "cleared")
    state = drive(project, "state", sup.RUN_ID)

    assert set(state.pop("ac_ids")) == sup.NEW_IDS
    assert state == {"route": "strategic", "pt_outcome": "mock-data-only", "paused_at_gate": None,
                     "branch": sup.BRANCH, "priority": "high", "request": _answers.REQUEST}


def test_list_and_status_show_the_planning_run_and_only_the_gate_it_waits_at(
        project, monkeypatch, capsys):
    # covers: DK-900d-1
    # angle: seam
    """The real `list` and `status` commands read what the graph wrote."""
    sup.scenario(project, monkeypatch)
    outcome = sup.start(project)

    for stage in ("mockdata", "po"):
        assert outcome.gate.stage == stage
        (entry,) = ok(["list"], project.install, capsys)["runs"]
        assert (entry["run_id"], entry["run_kind"], entry["name"], entry["status"]) == (
            sup.RUN_ID, "planning", f"Plan: {_answers.REQUEST}", "waiting_human")
        shown = ok(["status", sup.RUN_ID], project.install, capsys)
        (pending,) = shown["pending_interactions"]
        assert pending["interaction_id"] == outcome.gate.interaction_id
        assert pending["addressee"] == "person"
        assert {"approve", "cancel"} <= {choice["id"] for choice in pending["choices"]}
        for path in outcome.gate.paths:
            assert path in pending["text"], "the question names the files it is about (ADR-085 1.3)"
        assert shown["where_to_answer"] is not None
        assert shown["last_status_change"] is not None
        assert f"open_gate_{stage}" in [step["node_id"] for step in shown["steps"]]
        outcome = sup.answer(project, outcome)

    while outcome.status == "waiting_human":
        outcome = sup.answer(project, outcome)
    shown = ok(["status", sup.RUN_ID], project.install, capsys)
    assert (shown["status"], shown["pending_interactions"]) == ("completed", [])
