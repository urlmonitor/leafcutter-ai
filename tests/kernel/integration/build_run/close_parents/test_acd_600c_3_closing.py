"""ACD-600c-3 on the build route: finished parents close in the run's own commit."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.close_parents import _support as cp
from tests.kernel.integration.run_feedback import _gh_stand_in as gh

pytestmark = pytest.mark.shared_layout_reader


def _run(install: Path, base: Path, patch: pytest.MonkeyPatch, **options) -> sup.Project:
    """Build UXP-920a-1 up to the wait for its merge."""
    patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    project = cp.make(install, base, **options)
    gh.install(patch, project.workspace.parent)
    sup.scenario(project, patch)
    outcome = sup.start(project)
    assert outcome.status == "waiting_host", (outcome.status, project.record().failure)
    return project


def _untouched(project: sup.Project, *ac_ids: str) -> None:
    changed = sup.git(project.workspace, "diff", "--name-only", "HEAD^", "HEAD", "--",
                      *(cp.path_of(ac_id) for ac_id in ac_ids))
    assert changed == ""
    assert sup.git(project.workspace, "status", "--porcelain") == ""


def test_last_open_child_closes_parent_and_grandparent_in_the_runs_commit(
        install, tmp_path, monkeypatch):
    # covers: ACD-600c-3
    # angle: criterion
    project = _run(install, tmp_path, monkeypatch)

    result = cp.parents(project)
    assert result["error"] is None, result
    assert [entry["id"] for entry in result["closed"]] == [cp.PARENT, cp.GOAL]
    assert result["not_closed"] == []
    assert [cp.status_in_head(project, ac_id) for ac_id in (cp.BUILT, cp.PARENT, cp.GOAL)] == [
        "done"] * 3
    expected = cp.built_paths(project) | {cp.path_of(cp.PARENT), cp.path_of(cp.GOAL)}
    assert cp.commit_paths(project) == expected, "one commit; no other record of the store"
    assert sorted(cp.committed(project)) == sorted(expected)
    _untouched(project, cp.SIBLING, cp.ELSEWHERE, cp.ELSEWHERE_CHILD)
    assert cp.status_in_head(project, cp.ELSEWHERE) == "todo"


def test_open_sibling_leaves_parent_uncommitted_and_is_named(install, tmp_path, monkeypatch):
    # covers: ACD-600c-3
    # angle: criterion
    project = _run(install, tmp_path, monkeypatch, sibling="todo")

    result = cp.parents(project)
    assert (result["error"], result["closed"]) == (None, []), result
    (left,) = result["not_closed"]
    assert (left["id"], left["reason_code"]) == (cp.PARENT, "open_child"), left
    assert [child["id"] for child in left["children"]] == [cp.SIBLING]
    assert cp.commit_paths(project) == cp.built_paths(project)
    _untouched(project, cp.PARENT, cp.GOAL, cp.SIBLING)


@pytest.mark.parametrize("options, reason_code", [
    ({"parent_level": "L2"}, "no_own_test"),
    ({"parent_test": "failing"}, "writer_refused"),
])
def test_parent_not_proven_on_its_own_stays_open_without_failing_the_run(
        install, tmp_path, monkeypatch, options, reason_code):
    # covers: ACD-600c-3
    # angle: failure
    project = _run(install, tmp_path, monkeypatch, **options)

    result = cp.parents(project)
    assert (result["error"], result["closed"]) == (None, []), result
    (left,) = result["not_closed"]
    assert (left["id"], left["reason_code"]) == (cp.PARENT, reason_code), left
    assert left["reason"]
    assert cp.status_in_head(project, cp.BUILT) == "done"
    assert cp.commit_paths(project) == cp.built_paths(project)
    _untouched(project, cp.PARENT, cp.GOAL)
