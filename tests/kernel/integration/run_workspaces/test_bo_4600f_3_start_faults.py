"""BO-4600f-3: what a start records when the folder or the maker is not as expected."""

from __future__ import annotations

import logging

import pytest

from kernel.graphs.resuming import workspace as run_folder
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.run_workspaces._maker import (
    end_children,
    install_maker,
    partly_made_maker,
    write_maker,
)
from tests.kernel.integration.run_workspaces.test_bo_4600f_3_record_edges import timed_locate
from tests.kernel.run_list_support import ok

pytestmark = pytest.mark.shared_layout_reader


@pytest.mark.parametrize("maker_state, state", [
    pytest.param("incomplete", "creating", id="incomplete"),
    pytest.param("half-cleared", "clearing", id="half-cleared"),
])
def test_a_partly_made_workspace_is_recorded_from_the_makers_list(
        project, monkeypatch, capsys, maker_state, state):
    # covers: BO-4600f-3
    # angle: discrimination
    write_maker(project.install, partly_made_maker(
        listed_path=project.workspace.resolve(), state=maker_state))
    sup.scenario(project, monkeypatch)

    assert sup.start(project).status == "waiting_human", project.record().failure

    shown = ok(["status", sup.RUN_ID], project.install, capsys)
    assert shown["workspaces"] == [{
        "kind": "ac", "slug": "partly-made", "branch": "ac/partly-made",
        "path": str(project.workspace.resolve()), "state": state, "state_reason": None}]
    assert shown["branch"] == sup.BRANCH


@pytest.mark.parametrize("listed", [
    pytest.param("..", id="the-parent"),
    pytest.param("docs", id="a-folder-inside"),
    pytest.param("../another workspace", id="a-neighbour"),
])
def test_a_listed_workspace_of_another_folder_records_nothing(project, monkeypatch, listed):
    # covers: BO-4600f-3
    # angle: boundary
    write_maker(project.install, partly_made_maker(
        listed_path=(project.workspace / listed).resolve()))
    sup.scenario(project, monkeypatch)

    assert sup.start(project).status == "waiting_human", project.record().failure

    assert project.record().workspaces is None


def test_a_start_from_a_subfolder_records_the_workspace_it_lies_in(project, monkeypatch):
    # covers: BO-4600f-3
    # angle: boundary
    """The maker knows the top folder only."""
    expected = install_maker(project.install, project.workspace, slug="deep", branch=sup.BRANCH)
    sup.scenario(project, monkeypatch)
    module = sup.graph()

    module.start_planning_run(
        module.PlanningRequest(text="Show whether a plant can be bought", component="shop"),
        install_root=project.install, workspace=project.workspace / "docs" / "product-truth",
        run_id=sup.RUN_ID, settings_file=project.settings)

    recorded = project.record().workspaces
    assert recorded is not None, "nothing recorded"
    assert [(item.slug, item.path) for item in recorded] == [("deep", expected["path"])]


def test_a_branch_that_cannot_be_read_still_records_the_workspace(
        project, monkeypatch, caplog):
    # covers: BO-4600f-3
    # angle: failure
    install_maker(project.install, project.workspace, slug="no-branch", branch=sup.BRANCH)
    sup.scenario(project, monkeypatch)

    def refuse(folder):
        message = f"git cannot say the branch of {folder}"
        raise run_folder.WorkspaceUnavailable(message)

    monkeypatch.setattr(run_folder, "branch_of", refuse)

    with caplog.at_level(logging.WARNING):
        outcome = sup.start(project)

    assert outcome.status == "waiting_human", project.record().failure
    assert [item.slug for item in project.record().workspaces or []] == ["no-branch"]
    assert "git cannot say the branch" in caplog.text


@pytest.mark.parametrize("ending, code", [
    pytest.param("sys.exit(7)", 7, id="exit-7"),
    pytest.param("print('{\\\"status\\\": \\\"refused\\\"}'); sys.exit(2)", 2, id="refused"),
])
def test_the_warning_holds_the_exit_code_and_the_end_of_the_error_output(
        project, monkeypatch, caplog, ending, code):
    # covers: BO-4600f-3
    # angle: failure
    write_maker(project.install, (
        "import sys\n"
        "sys.stderr.write('FIRST-LINE ' + 'x' * 5000 + ' LAST-LINE')\n"
        f"{ending}\n"))
    sup.scenario(project, monkeypatch)

    with caplog.at_level(logging.WARNING):
        assert sup.start(project).status == "waiting_human", project.record().failure

    assert f"exit code {code}" in caplog.text, caplog.text[-1500:]
    if code == 7:  # a maker that gave no answer: its error output is all there is to go on
        assert "LAST-LINE" in caplog.text and "FIRST-LINE" not in caplog.text


def test_a_list_call_that_leaves_a_child_behind_does_not_hold_up_the_start(
        project, monkeypatch, caplog):
    # covers: BO-4600f-3
    # angle: failure
    """`locate` answers INCOMPLETE; the `list` that follows hangs."""
    write_maker(project.install, partly_made_maker(list_hangs=True))
    monkeypatch.setattr("kernel.graphs.run_workspaces._LOCATE_SECONDS", 2)
    sup.scenario(project, monkeypatch)
    asked = timed_locate(monkeypatch)

    try:
        with caplog.at_level(logging.WARNING):
            outcome = sup.start(project)
    finally:
        end_children(project.install)

    assert outcome.status == "waiting_human", project.record().failure
    assert "no answer within 2 s" in caplog.text, "control: the list call was made"
    assert asked[0] < 40, "the start waited for what the maker left behind"
    assert project.record().workspaces is None
