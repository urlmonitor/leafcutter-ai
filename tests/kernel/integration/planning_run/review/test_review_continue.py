"""DK-900d-1 review: a failed or dead run can be continued, and no gate writes elsewhere."""

from __future__ import annotations

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.review import _seeds

pytestmark = pytest.mark.shared_layout_reader


def _continue(project):
    return sup.graph().continue_planning_run(sup.RUN_ID, install_root=project.install)


def test_a_refused_commit_is_continued_without_a_second_model_call(project, monkeypatch):
    # covers: DK-900d-1
    # angle: real_artifact
    sup.scenario(project, monkeypatch)
    outcome = sup.advance_to(project, sup.start(project), "po")
    project.answer_commits_with("hook_failed")
    assert sup.answer(project, outcome).status == "failed"
    calls = project.roles()
    (project.workspace.parent / "commit-answer.json").unlink()

    outcome = _continue(project)

    assert (outcome.status, outcome.gate.stage) == ("waiting_human", "ba")
    assert project.roles() == [*calls, "business-analyst"]
    assert project.record().failure is None
    assert len(project.commits()) == 3, "the mock data, the refused and the repeated save"


def test_a_run_killed_during_the_check_is_continued(project, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    sup.start(project)
    _seeds.killed_in_check(project)
    assert project.record().status.value == "running"
    assert project.store_changes() == "", "the check never wrote into the workspace"

    outcome = _continue(project)

    assert (outcome.status, outcome.gate.stage) == ("waiting_human", "po")
    assert not (project.store().run_dir(sup.RUN_ID) / "t").exists()


def test_only_a_stopped_run_without_a_pending_gate_is_continued(project, monkeypatch):
    # covers: DK-900d-1
    # angle: boundary
    sup.scenario(project, monkeypatch)
    refused = sup.graph().PlanningRefused
    with pytest.raises(refused):
        _continue(project)
    outcome = sup.start(project)
    with pytest.raises(refused, match="gate_mockdata"):
        _continue(project)
    sup.answer(project, outcome, "cancel")
    with pytest.raises(refused):
        _continue(project)


def test_an_unclean_store_stops_a_run_before_the_first_model_call(project, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    (project.workspace / "docs/acceptance-criteria/half.yaml").write_text("a: 1\n",
                                                                          encoding="utf-8")

    outcome = sup.start(project)

    failure = project.record().failure
    assert (outcome.status, failure.node, failure.code) == (
        "failed", "start_run", "uncommitted_store_changes")
    assert project.roles() == []


@pytest.mark.parametrize("checkout", [("-b", "main"), ("-b", "other"), ("--detach",)])
def test_the_final_approval_is_refused_on_another_branch_and_stays_available(
        project, monkeypatch, checkout):
    # covers: DK-900d-1
    # angle: boundary
    sup.scenario(project, monkeypatch)
    outcome = sup.advance_to(project, sup.start(project), "test_design")
    sup.git(project.workspace, "checkout", "-q", *checkout)

    with pytest.raises(sup.graph().DecisionRefused):
        sup.answer(project, outcome)

    assert project.store_changes() == "" and project.record().status.value == "waiting_human"
    sup.git(project.workspace, "checkout", "-q", sup.BRANCH)
    assert sup.answer(project, outcome).status == "completed"
