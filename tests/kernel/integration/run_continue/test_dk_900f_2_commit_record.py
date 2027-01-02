"""DK-900f-2: a run killed between its commit and the record of the commit step continues."""

from __future__ import annotations

import pytest

from tests.kernel.integration.build_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader


class Killed(BaseException):
    """Ends a drive the way a killed process does: nothing gets to record a failure."""


@pytest.fixture
def project(build_install, tmp_path, monkeypatch) -> sup.Project:
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    made = sup.make_project(build_install, tmp_path)
    sup.git(made.workspace, "checkout", "-q", "--", "docs/INDEX.md")
    return made


@pytest.mark.parametrize("dies_in", ["adopt", "record_step"])
def test_a_kill_after_the_ledger_moved_to_the_commit_does_not_block_the_run(
        project, monkeypatch, dies_in):
    # covers: DK-900f-2
    # angle: failure
    sup.scenario(project, monkeypatch)
    from kernel.graphs import runtime
    from kernel.graphs.workspace_steps import tree

    owner = tree.Ledger if dies_in == "adopt" else runtime
    real = getattr(owner, dies_in)
    head_before = project.head()

    def die(*args, **kwargs):
        moved = project.head() != head_before
        if dies_in == "adopt":
            after = moved and args[0].head() == project.head()
        else:
            after = moved and args[2] == "commit"
        if after:
            raise Killed("the process died here")
        return real(*args, **kwargs)

    monkeypatch.setattr(owner, dies_in, die)
    with pytest.raises(Killed):
        sup.start(project)
    paid, committed = len(project.calls), project.head()
    assert committed != head_before, "the commit was made"
    monkeypatch.setattr(owner, dies_in, real)

    outcome = sup.graph().continue_build_run(sup.RUN_ID, install_root=project.install)

    assert outcome.status == "waiting_host", project.record().failure
    assert (len(project.calls), project.head()) == (paid, committed), "no second commit or call"
    assert len(project.step_calls("commit_changes")) == 1
    assert project.nodes().count("commit") == 1, "the commit step is now recorded once"
