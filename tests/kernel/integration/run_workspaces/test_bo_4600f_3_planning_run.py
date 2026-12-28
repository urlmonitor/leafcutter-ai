"""BO-4600f-3: a planning run started in a workspace names it in the run list and the status.

The run is started through the route's public entry, as the `run` command's worker does it, and
read with the real `list` and `status` commands. Nothing writes the workspace into the record by
hand: that the runner records it is what is under test.
"""

from __future__ import annotations

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.run_workspaces._maker import install_maker
from tests.kernel.run_list_support import ok

pytestmark = pytest.mark.shared_layout_reader


def _answers_of(project: sup.Project, capsys) -> tuple[dict, dict]:
    """Return (list entry, status object) of the run."""
    (entry,) = ok(["list"], project.install, capsys)["runs"]
    return entry, ok(["status", sup.RUN_ID], project.install, capsys)


def test_a_waiting_planning_run_names_the_workspace_it_was_started_in(
        project, monkeypatch, capsys):
    # covers: BO-4600f-3
    # angle: reachability
    expected = install_maker(
        project.install, project.workspace, slug="planning-run", branch=sup.BRANCH)
    sup.scenario(project, monkeypatch)

    outcome = sup.start(project)

    assert outcome.status == "waiting_human", project.record().failure
    for answer in _answers_of(project, capsys):
        assert answer["workspaces"] == [expected]
        assert answer["branch"] == sup.BRANCH


def test_a_failed_run_names_a_workspace_whose_slug_is_not_its_branch(
        project, monkeypatch, capsys):
    # covers: BO-4600f-3
    # angle: seam
    """A workspace made for one line of work and now on another: the slug comes from the maker."""
    expected = install_maker(
        project.install, project.workspace, slug="feedback-loops", branch="ac/feedback-loops")
    sup.scenario(project, monkeypatch)

    outcome = sup.start(project, flow=None, nodes=())

    assert outcome.status == "failed"
    for answer in _answers_of(project, capsys):
        workspaces = [
            {key: value for key, value in item.items() if key != "branch"}
            for item in answer["workspaces"]]
        assert workspaces == [{key: value for key, value in expected.items() if key != "branch"}]
