"""BO-4600f-3: what a recorded workspace folder means to the person's commands.

A recorded folder is one the answer key may not lie in, and it may be gone by the time the
person answers.
"""

from __future__ import annotations

import shutil

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.answer import _support as answering
from tests.kernel.integration.run_answer._support import Person
from tests.kernel.integration.run_workspaces._maker import install_maker

pytestmark = pytest.mark.shared_layout_reader


@pytest.fixture
def install(shared_reference_layout, tmp_path):
    """An install of its own, so that its maker can be replaced."""
    made = tmp_path / "consumer" / ".leafcutter"
    shutil.copytree(shared_reference_layout / ".leafcutter", made)
    shutil.copyfile(sup.HERE / "_commit_stand_in.py", made / "scripts" / "commit_changes.py")
    return made


def test_answer_still_works_on_a_run_whose_recorded_workspace_was_removed(
        install, tmp_path, monkeypatch):
    # covers: BO-4600f-3
    # angle: seam
    """Approving is refused and records nothing; the run can still be cancelled."""
    expected = install_maker(
        install, tmp_path / "authoring workspace", slug="gone", branch=sup.BRANCH)
    waiting = answering.waiting_at(install, tmp_path, monkeypatch, "mockdata")
    assert [w.path for w in waiting.record().workspaces] == [expected["path"]]
    steps = waiting.node_ids()
    waiting.project.workspace.rename(tmp_path / "removed")

    code, answer = waiting.command("answer", console=Person(waiting.run_id, "approve"))

    assert code == 2 and answer["reason"]["code"] == "answer_refused", answer
    waiting.assert_nothing_recorded(steps)

    code, answer = waiting.command("answer", console=Person(waiting.run_id, ":cancel", "y"))

    assert code == 0, answer
    assert waiting.record().status.value == "cancelled"


def test_the_answer_key_is_refused_inside_the_workspace_of_a_run_a_library_started(
        install, tmp_path, monkeypatch):
    # covers: BO-4600f-3
    # angle: discrimination
    """No `run` command wrote a request, so only the recorded workspace names the folder."""
    answering.prepare_environment(monkeypatch)
    project = sup.make_project(install, tmp_path)
    install_maker(install, project.workspace, slug="library", branch=sup.BRANCH)
    sup.scenario(project, monkeypatch)
    outcome = sup.start(project)
    assert outcome.status == "waiting_human", project.record().failure
    assert not (project.log_root / "runs" / sup.RUN_ID / "request.json").exists()
    inside = project.workspace / "config" / "leafcutter"
    waiting = answering.Waiting(project, inside, monkeypatch, outcome)
    steps = waiting.node_ids()

    code, answer = waiting.command("answer", console=Person(sup.RUN_ID, "approve"))

    assert code == 2 and answer["reason"]["code"] == "key_location_refused", answer
    assert not (inside / "answer.key").exists()
    waiting.assert_nothing_recorded(steps)
