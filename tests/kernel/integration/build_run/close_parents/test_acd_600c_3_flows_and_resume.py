"""ACD-600c-3 on the build route: derived product truth, and a crash around the done mark."""

from __future__ import annotations

import json

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.close_parents import _support as cp
from tests.kernel.integration.run_feedback import _gh_stand_in as gh

pytestmark = pytest.mark.shared_layout_reader


class Killed(BaseException):
    """Ends a drive the way a killed process does: nothing gets to record a failure."""


def _project(install, base, patch, **options) -> sup.Project:
    patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    project = cp.make(install, base, flows=True, **options)
    gh.install(patch, project.workspace.parent)
    sup.scenario(project, patch)
    return project


def _step_statuses(project: sup.Project) -> dict[str, str]:
    flow = json.loads(cp.in_head(project, cp.FLOW))
    return {step["id"]: step["impl_status"] for step in flow["steps"]}


@pytest.mark.parametrize("sibling, bought", [("done", "done"), ("todo", "not_started")])
def test_flow_and_index_follow_the_new_statuses_in_the_same_commit(
        install, tmp_path, monkeypatch, sibling, bought):
    # covers: ACD-600c-3
    # angle: real_artifact
    """``todo``: no parent closes, but the built record's own status still changed."""
    project = _project(install, tmp_path, monkeypatch, sibling=sibling)
    other = (project.workspace / cp.OTHER_FLOW).read_bytes()

    assert sup.start(project).status == "waiting_host", project.record().failure

    assert _step_statuses(project) == {"see-badge": "done", "buy": bought}
    index = json.loads(cp.in_head(project, cp.INDEX))
    summary = index["by_flow"]["shop/buy-a-plant"]["impl_summary"]
    assert summary["done"] == (2 if bought == "done" else 1), summary
    assert {cp.FLOW, cp.INDEX} <= cp.commit_paths(project)
    assert cp.OTHER_FLOW not in cp.commit_paths(project)
    assert (project.workspace / cp.OTHER_FLOW).read_bytes() == other
    cp.assert_truth_is_current(project)


@pytest.mark.parametrize("point", ["after_first_write", "before_step_recorded"])
def test_a_run_killed_in_the_done_mark_loses_and_repeats_nothing(
        install, tmp_path, monkeypatch, point):
    # covers: ACD-600c-3
    # angle: failure
    project = _project(install, tmp_path, monkeypatch)
    from kernel.graphs import runtime
    from kernel.graphs.workspace_steps import tree

    killed: list[str] = []
    with monkeypatch.context() as crash:
        if point == "after_first_write":
            real_write = tree.Ledger.write

            def write(ledger, node, path, content):
                real_write(ledger, node, path, content)
                if node == "mark_done":
                    killed.append(path)
                    raise Killed

            crash.setattr(tree.Ledger, "write", write)
        else:
            real_record = runtime.record_step

            def record(store, run_id, node, *args, **kwargs):
                if node == "mark_done":
                    killed.append(node)
                    raise Killed
                return real_record(store, run_id, node, *args, **kwargs)

            crash.setattr(runtime, "record_step", record)
        with pytest.raises(Killed):
            sup.start(project)
    assert len(killed) == 1 and cp.committed(project) == []

    outcome = sup.graph().continue_build_run(sup.RUN_ID, install_root=project.install)

    assert outcome.status == "waiting_host", project.record().failure
    result = cp.parents(project)
    assert result["error"] is None, result
    assert [entry["id"] for entry in result["closed"]] == [cp.PARENT, cp.GOAL], (
        "a parent closed before the crash is still named as closed by this run")
    expected = cp.built_paths(project) | {
        cp.path_of(cp.PARENT), cp.path_of(cp.GOAL), cp.FLOW, cp.INDEX}
    assert cp.commit_paths(project) == expected
    assert len(project.step_calls("commit_changes")) == 1
    assert project.nodes().count("mark_done") == 1
    assert _step_statuses(project) == {"see-badge": "done", "buy": "done"}
    cp.assert_truth_is_current(project)
