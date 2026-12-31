"""DK-900b-1: sixteen steps, four of which call a model; every routine step costs zero."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

_RUNS: dict = {}
STARTED_BY = "route:build-feature"


@pytest.fixture
def finished(install, tmp_path_factory) -> sup.Project:
    """One run taken to the merged pull request, shared by the tests that only read it."""
    if install not in _RUNS:
        with pytest.MonkeyPatch.context() as patch:
            patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
            project = sup.make_project(install, tmp_path_factory.mktemp("finished"))
            sup.scenario(project, patch)
            _record_of_the_run_command(project)
            sup.start(project)
            if project.outcomes[-1].status == "waiting_host":
                sup.notify(project, 4)
                sup.notify(project, 6, merged=True)
        _RUNS[install] = project
    project = _RUNS[install]
    last = project.outcomes[-1]
    assert last.status == "completed", (last.status, project.record().failure)
    return project


def _record_of_the_run_command(project: sup.Project) -> None:
    """The record `leafcutter run build-feature` writes before the route starts (DK-900e-1)."""
    from kernel.persistence.base import RunRecord

    now = datetime.now(UTC)
    project.store().create_run(RunRecord(
        run_id=sup.RUN_ID, root_task_id=STARTED_BY, created_at=now, updated_at=now))


def test_exactly_four_steps_call_a_model_and_each_has_one_usage_record(finished):
    # covers: DK-900b-1
    # angle: criterion
    steps = finished.steps()

    assert [(step.node_id, step.node_kind) for step in steps] == sup.ORDER
    models = [step for step in steps if step.model_called]
    assert [step.node_id for step in models] == sup.MODEL_STEPS
    assert [len(step.usage) for step in models] == [1] * 4
    assert [step.usage[0].input_tokens for step in models] == [
        used["input_tokens"] for used in finished.usage]
    assert [step.context_tokens for step in models] == [
        used["input_tokens"] for used in finished.usage]
    assert [call["role"] for call in finished.calls] == list(_answers.ROLES)
    for call in finished.calls:
        assert "out-of-stock" in call["goal"], f"{call['role']} was not sent the requirement"


def test_the_other_twelve_steps_call_no_model_have_no_usage_and_zero_starting_context(finished):
    # covers: DK-900b-1
    # angle: criterion
    routine = [step for step in finished.steps() if not step.model_called]

    assert len(routine) == 12
    for step in routine:
        assert (step.node_kind, step.context_tokens, step.usage) == ("code", 0, []), step
    # The gates are the fast lane's commands: their own answers, on the real repository.
    red = finished.step("red_gate").output
    assert (red["gate_passed"], red["reason"]) == (True, None)
    assert [entry["ac_id"] for entry in red["red"]] == [_answers.AC_ID]
    green = finished.step("green_gate").output
    assert (green["green"], green["coverage_ok"], green["uncovered_ac_ids"]) == (True, True, [])
    wrong = finished.step("wrong_version_check").output
    assert (wrong["gate_passed"], wrong["stopped_at"]) == (True, None), wrong
    assert wrong["writer"]["written"] is True and wrong["verdict"]["applicable"] is True
    assert finished.step("mark_done").output["all_done"] is True
    assert finished.requirement()["work_status"] == "done"
    # Exactly the reported files, the changelog entry and the claimed record are committed.
    (entry,) = sorted((finished.workspace / "changelogs").glob("*.md"))
    (commit,) = finished.step_calls("commit_changes")
    assert sorted(commit["paths"]) == sorted([
        _answers.SOURCE_PATH, _answers.TEST_PATH, f"changelogs/{entry.name}",
        _answers.RECORD_PATH])
    assert _answers.AC_ID in commit["message"]
    assert [call["step"] for call in finished.step_calls()] == [
        "commit_changes", "sync_with_main", "open_pr"]


def test_run_reports_four_model_steps_and_twelve_code_steps(finished):
    # covers: DK-900b-1
    # angle: criterion
    state = sup.graph().read_build_state(sup.RUN_ID, install_root=finished.install)

    assert (state["model_steps"], state["code_steps"]) == (4, 12)
    assert (state["ac_id"], state["branch"]) == (_answers.AC_ID, _answers.BRANCH)


def test_total_usage_equals_the_sum_of_the_four_model_steps_usage_records(finished):
    # covers: DK-900b-1
    # angle: criterion
    """Every call reports different numbers, so a missed or doubled record changes the total."""
    from kernel.graphs.runtime import run_usage

    expected = {name: sum(used[name] for used in finished.usage) for name in sup.FIELDS}
    assert len(finished.usage) == 4
    recorded = run_usage(finished.store(), sup.RUN_ID)
    assert {name: recorded[name] for name in sup.FIELDS} == expected
    total = finished.outcomes[-1].usage_total
    assert {name: total[name] for name in sup.FIELDS} == expected


def test_run_directory_holds_checkpoint_run_record_and_step_records(finished):
    # covers: DK-900b-1
    # angle: real_artifact
    folder = finished.log_root / "runs" / sup.RUN_ID

    assert (folder / "checkpoints.sqlite").stat().st_size > 0
    saved = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    assert (saved["run_kind"], saved["name"], saved["status"]) == (
        "build", _answers.AC_ID, "completed")
    assert saved["root_task_id"] == STARTED_BY, "the record of `run` must be adopted"
    for node in sup.MODEL_STEPS:
        assert (folder / node / "attempt-1" / "result.json").is_file(), node
    for attempt in (1, 2):
        written = folder / "watch_merge" / f"attempt-{attempt}" / "result.json"
        assert json.loads(written.read_text(encoding="utf-8"))["model_called"] is False
    assert [outcome.status for outcome in finished.outcomes] == [
        "waiting_host", "waiting_host", "completed"]
    assert [outcome.gate for outcome in finished.outcomes] == [None] * 3


def test_build_run_is_reachable_through_the_graph_node_seam_in_a_subprocess(project):
    # covers: DK-900b-1
    # angle: reachability
    """The install's route and the real run_assignment; every notification in a new process."""
    answered = sup.drive(project, "red", "start", str(project.workspace), sup.RUN_ID,
                         str(project.settings))
    assert answered == {"status": "waiting_host", "gate": None, "roles": list(_answers.ROLES)}
    assert project.nodes() == [node for node, _ in sup.ORDER[:-2]]

    for done, merged, status in ((4, False, "waiting_host"), (6, True, "completed")):
        answered = sup.drive(project, "red", "resume", sup.RUN_ID,
                             json.dumps(sup.checks(done, merged=merged)))
        assert answered == {"status": status, "gate": None, "roles": []}, (
            "a wake-up calls no model")

    assert project.nodes() == [node for node, _ in sup.ORDER]
    pins = (project.install / "requirements-standalone-graph.txt").read_text(encoding="utf-8")
    assert "langgraph-checkpoint-sqlite==" in pins
