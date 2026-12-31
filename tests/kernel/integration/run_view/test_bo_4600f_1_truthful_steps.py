"""BO-4600f-1: what the list says about the steps of a run that stopped, was cancelled, was
redrafted or waits, read after real runs through the real command."""

from __future__ import annotations

import json

import pytest

from kernel.contracts.enums import RunStatus
from kernel.graphs.routes import Route
from tests.kernel import run_view_support as view
from tests.kernel.integration.build_run import _support as build
from tests.kernel.integration.planning_run import _support as planning
from tests.kernel.integration.run_view import _support as sup
from tests.kernel.run_list_support import QUESTION_ID, make_install, ok, write_run

pytestmark = pytest.mark.shared_layout_reader


def _no_active_step(entry: dict, status: dict) -> None:
    active = {name: state for name, state in sup.statuses(status).items() if state in sup.ACTIVE}
    assert not active, f"the run is {entry['status']} but steps are {active}"
    assert entry["waiting_for"] is None


def test_step_stopped_over_its_allowance_reads_failed(
    shared_reference_layout, tmp_path_factory, monkeypatch, capsys,
):
    # covers: BO-4600f-1
    # angle: seam
    project = sup.planning_project(shared_reference_layout, tmp_path_factory, monkeypatch)
    project.allow(author_po=10)
    outcome = planning.start(project)
    while outcome.status == "waiting_human":
        outcome = planning.answer(project, outcome)
    assert project.record().failure.code == "context_allowance_exceeded"

    entry, status = sup.shown(project.install, planning.RUN_ID, capsys)

    assert entry["status"] == "failed"
    assert sup.statuses(status)["author_po"] == "failed", sup.statuses(status)
    assert entry["failed_leaf_count"] == 1
    assert status["current_step_id"] == "author_po"


@pytest.mark.parametrize("kind", ["planning", "build"])
def test_cancelled_waiting_run_has_no_step_still_running_or_waiting(
    shared_reference_layout, tmp_path_factory, tmp_path, monkeypatch, capsys, kind,
):
    # covers: BO-4600f-1
    # angle: reachability
    from kernel.graphs import cli, run_control
    from kernel.interaction import channel_proof

    for marker in run_control.HOST_CLI_MARKERS:
        monkeypatch.delenv(marker, raising=False)
    if kind == "planning":
        project = sup.planning_project(shared_reference_layout, tmp_path_factory, monkeypatch)
        run_id = planning.RUN_ID
        assert planning.start(project).status == "waiting_human"
    else:
        project = sup.build_project(shared_reference_layout, tmp_path_factory, monkeypatch)
        run_id = build.RUN_ID
        assert build.start(project).status == "waiting_host"
    config = tmp_path / "user config"
    proof = channel_proof.compute_proof(
        channel_proof.load_or_create_key(config), run_id, "cancel", 0, "atlas", {})
    capsys.readouterr()

    code = cli.main(["cancel", run_id, "--channel", "atlas", "--proof", proof],
                    install_root=project.install, config_dir=config)

    assert code == 0, capsys.readouterr().out
    entry, status = sup.shown(project.install, run_id, capsys)
    assert entry["status"] == "cancelled"
    _no_active_step(entry, status)


@pytest.mark.parametrize(("step_status", "extra"), [
    ("running", []), ("waiting_human", ["--resume", QUESTION_ID])],
    ids=["first-drive", "continuation"])
def test_crashed_worker_leaves_no_step_running_or_waiting(
    tmp_path, capsys, step_status, extra,
):
    # covers: BO-4600f-1
    # angle: failure
    """The record is what the answer command or the route leaves before the worker dies."""
    from kernel.graphs import worker

    def load():
        def start(request, **kwargs):
            message = "the route process broke"
            raise RuntimeError(message)

        return (lambda *ids, **fields: None), start

    install, log_root = make_install(tmp_path)
    run_id = "gr-plan-00000009"
    write_run(log_root, run_id, RunStatus.RUNNING, route="plan-feature", run_kind="planning",
              subject="crash", steps=view.steps_of("done", step_status, "pending"))
    (log_root / "runs" / run_id / "request.json").write_text(json.dumps(
        {"route": "plan-feature", "subject_ids": [], "fields": {},
         "workspace": str(tmp_path)}), encoding="utf-8")

    code = worker.main([run_id, *extra], install_root=install,
                       routes={"plan-feature": Route("plan-feature", load)})

    assert code == 1
    entry, status = sup.shown(install, run_id, capsys)
    assert (entry["status"], status["failure"]["code"]) == ("failed", "worker_failed")
    _no_active_step(entry, status)


def test_redraft_after_a_failed_check_sets_the_later_steps_back_to_pending(
    shared_reference_layout, tmp_path_factory, monkeypatch,
):
    # covers: BO-4600f-1
    # angle: seam
    project = sup.planning_project(shared_reference_layout, tmp_path_factory, monkeypatch)
    from kernel.standalone_agent.families.planning import family, records

    outcome = planning.start(project)
    good = family.STAGES["features"]
    monkeypatch.setitem(
        family.STAGES, "features", good._replace(stand_in=records.stand_in_features))
    outcome = planning.answer(project, outcome)
    assert (outcome.status, project.record().failure.node) == ("failed", "check_po")
    monkeypatch.setitem(family.STAGES, "features", good)
    seen = sup.watch_steps(
        monkeypatch, project.log_root / "runs" / planning.RUN_ID / "run.json")

    outcome = planning.graph().continue_planning_run(
        planning.RUN_ID, install_root=project.install)

    assert (outcome.status, outcome.gate.stage) == ("waiting_human", "po")
    role, steps = seen[0]
    assert (role, steps["author_po"]) == ("product-owner", "running")
    assert sup.not_pending_after(steps, "author_po") == {}


def test_redraft_after_a_failed_green_gate_sets_the_later_steps_back_to_pending(
    shared_reference_layout, tmp_path_factory, monkeypatch,
):
    # covers: BO-4600f-1
    # angle: seam
    project = sup.build_project(shared_reference_layout, tmp_path_factory, monkeypatch)
    from kernel.graphs.build_run import gate_steps

    real = gate_steps._gate
    failed: list[str] = []

    def red_once(env, state, node, command):
        if command == "verify_green_and_coverage" and not failed:
            failed.append(node)
            return {"green": False, "coverage_ok": False}
        return real(env, state, node, command)

    monkeypatch.setattr(gate_steps, "_gate", red_once)
    seen = sup.watch_steps(monkeypatch, project.log_root / "runs" / build.RUN_ID / "run.json")

    assert build.start(project).status == "waiting_host", project.record().failure

    drafts = [steps for role, steps in seen if role == "python-coder"]
    assert failed and len(drafts) == 2, "the coder redrafted once"
    assert drafts[1]["implement"] == "running"
    assert sup.not_pending_after(drafts[1], "implement") == {}


def test_run_waiting_for_its_merge_says_it_waits_for_the_checks_on_github(
    shared_reference_layout, tmp_path_factory, monkeypatch, capsys,
):
    # covers: BO-4600f-1
    # angle: criterion
    project = sup.build_project(shared_reference_layout, tmp_path_factory, monkeypatch)
    assert build.start(project).status == "waiting_host"

    entry, status = sup.shown(project.install, build.RUN_ID, capsys)

    line = entry["waiting_for"]
    assert line and "github" in line.lower() and "check" in line.lower(), line
    assert "agent session" not in line.lower(), line
    assert status["waiting_for"] == line


def test_real_planning_run_shows_the_steps_of_the_path_triage_and_classification_chose(
    shared_reference_layout, tmp_path_factory, monkeypatch, capsys,
):
    # covers: BO-4600f-1
    # angle: real_artifact
    """Strategic, mock data only: mock data, then features, behaviour, details, test design."""
    def stage(name):
        return [f"{verb}_{name}" for verb in ("author", "check", "gate", "save")]

    expected = [
        "start_run", "triage", "classify", *stage("mockdata"), *stage("po"), *stage("ba"),
        *stage("itpo"), "design_prepass", "author_test_design", "check_test_design",
        "gate_test_design", "approve_acs", "save_test_design"]
    project = sup.planning_project(shared_reference_layout, tmp_path_factory, monkeypatch)
    outcome = planning.start(project)

    entry, status = sup.shown(project.install, planning.RUN_ID, capsys)

    assert list(sup.statuses(status)) == expected
    assert entry["progress"] == view.progress(5, len(expected))
    assert status["current_step_id"] == "gate_mockdata"
    while outcome.status == "waiting_human":
        outcome = planning.answer(project, outcome)
    done = ok(["status", planning.RUN_ID], project.install, capsys)
    assert list(sup.statuses(done)) == expected, "no step was added on the way"
    assert done["progress"] == view.progress(len(expected), len(expected))
