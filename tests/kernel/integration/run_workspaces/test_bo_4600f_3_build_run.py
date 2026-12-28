"""BO-4600f-3: a build run started in a workspace names it in the run list and the status."""

from __future__ import annotations

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.run_workspaces._maker import install_maker
from tests.kernel.run_list_support import ok

pytestmark = pytest.mark.shared_layout_reader


@pytest.fixture
def project(build_install, tmp_path, monkeypatch) -> sup.Project:
    """A build project on an install of its own, so that its maker can be replaced."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    return sup.make_project(build_install, tmp_path)


def test_a_build_run_names_the_workspace_it_was_started_in(project, monkeypatch, capsys):
    # covers: BO-4600f-3
    # angle: reachability
    branch = sup.git(project.workspace, "branch", "--show-current").strip()
    expected = install_maker(
        project.install, project.workspace, slug="build-run-work", branch=branch)
    sup.scenario(project, monkeypatch)

    outcome = sup.start(project)

    assert project.record().workspaces is not None, (outcome.status, "no workspace recorded")
    (entry,) = ok(["list"], project.install, capsys)["runs"]
    for answer in (entry, ok(["status", sup.RUN_ID], project.install, capsys)):
        assert answer["workspaces"] == [expected]
        assert answer["branch"] == branch
