"""ACD-600c-3 on the build route: what a stopped run takes back, and what it writes elsewhere."""

from __future__ import annotations

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.close_parents import _support as cp
from tests.kernel.integration.planning_run.answer import _race
from tests.kernel.integration.run_feedback import _gh_stand_in as gh

pytestmark = pytest.mark.shared_layout_reader

_MARKED = (cp.path_of(cp.BUILT), cp.path_of(cp.PARENT), cp.path_of(cp.GOAL), cp.FLOW, cp.INDEX)


@pytest.mark.parametrize("ending", ["final-failure", "cancel"])
def test_a_run_that_ends_before_its_commit_takes_back_what_the_done_mark_wrote(
        install, tmp_path, monkeypatch, ending):
    # covers: ACD-600c-3
    # angle: failure
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    project = cp.make(install, tmp_path, flows=True)
    gh.install(monkeypatch, project.workspace.parent)
    sup.scenario(project, monkeypatch)
    from kernel.graphs import runtime
    from kernel.graphs.build_run.request import StageStop

    other = project.workspace / cp.OTHER_FLOW
    written: list[str] = []
    real_record = runtime.record_step

    def record(store, run_id, node, *args, **kwargs):
        if node != "mark_done" or written:
            return real_record(store, run_id, node, *args, **kwargs)
        written.extend(sup.git(project.workspace, "diff", "--name-only").split())
        other.write_bytes(other.read_bytes() + b"\n")  # a person's edit, made meanwhile
        if ending == "cancel":
            _race.write_cancel(project.store(), sup.RUN_ID)
        raise StageStop("mark_done", kind="crashed", code="stopped_here", restartable=False,
                        remedy="stopped by the test")

    monkeypatch.setattr(runtime, "record_step", record)

    outcome = sup.start(project)

    assert outcome.status == ("cancelled" if ending == "cancel" else "failed")
    assert set(_MARKED) <= set(written), "control: the done mark wrote all of them"
    changed = sup.git(project.workspace, "diff", "--name-only").split("\n")
    assert [path for path in _MARKED if path in changed] == []
    assert cp.OTHER_FLOW in changed, "the person's edit stays"
    assert cp._answers.SOURCE_PATH in changed, "the built files stay"


@pytest.mark.parametrize("composite", [False, True])
def test_nothing_is_written_into_a_repository_around_the_run_folder(
        install, tmp_path, monkeypatch, composite):
    # covers: ACD-600c-3
    # angle: failure
    """A composite also has its done mark tried at the start, on a store in the run folder."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    unrelated = tmp_path
    sup.git(unrelated, "init", "-q")
    sup.git(unrelated, "-c", "user.email=a@example.invalid", "-c", "user.name=A",
            "commit", "-q", "--allow-empty", "-m", "someone else's repository")
    child = {**cp._answers.RECORD, "id": "UXP-920a-1-i", "work_status": "done"}
    if composite:
        project = sup.make_project(
            install, tmp_path, changes={"covered_by": [child["id"]]}, others=(child,))
        sup._put(project.workspace / "unit_tests" / "test_child.py", cp._proof(child["id"]))
        sup.git(project.workspace, "add", "-A")
        sup.git(project.workspace, "commit", "-q", "-m", "cover the child")
        sup.git(project.workspace, "update-ref", "refs/remotes/origin/main", "HEAD")
    else:
        project = cp.make(install, tmp_path)
    gh.install(monkeypatch, project.workspace.parent)
    sup.scenario(project, monkeypatch)

    assert sup.start(project).status == "waiting_host", project.record().failure

    assert project.requirement()["work_status"] == "done"
    assert list((unrelated / ".git").glob("leafcutter-*")) == []


def test_a_generator_that_already_fails_does_not_fail_the_build(install, tmp_path, monkeypatch):
    # covers: ACD-600c-3
    # angle: failure
    """The store was broken before this run: parents still close, no derived file is written."""
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    project = cp.make(install, tmp_path, flows=True)
    sup._put(project.workspace / cp.TRUTH / "scripts" / "generate_product_truth.py",
             "raise SystemExit('the store is broken')\n")
    sup.git(project.workspace, "commit", "-q", "-am", "a generator that fails")
    sup.git(project.workspace, "update-ref", "refs/remotes/origin/main", "HEAD")
    gh.install(monkeypatch, project.workspace.parent)
    sup.scenario(project, monkeypatch)

    assert sup.start(project).status == "waiting_host", project.record().failure

    assert "the store is broken" in project.step("mark_done").output["product_truth_error"]
    assert [entry["id"] for entry in cp.parents(project)["closed"]] == [cp.PARENT, cp.GOAL]
    assert not {cp.FLOW, cp.INDEX} & cp.commit_paths(project)
