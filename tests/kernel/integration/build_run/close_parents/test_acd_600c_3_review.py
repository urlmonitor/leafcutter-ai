"""ACD-600c-3 on the build route: what the commit derives, and what a person is told."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.close_parents import _support as cp
from tests.kernel.integration.run_feedback import _gh_stand_in as gh

pytestmark = pytest.mark.shared_layout_reader

_GENERATOR = f"{cp.TRUTH}/scripts/generate_product_truth.py"


def _project(install: Path, base: Path, patch: pytest.MonkeyPatch, **options) -> sup.Project:
    patch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    project = cp.make(install, base, flows=True, **options)
    gh.install(patch, project.workspace.parent)
    sup.scenario(project, patch)
    return project


def _commit_as_main(project: sup.Project) -> None:
    sup.git(project.workspace, "commit", "-q", "-am", "the store as main has it")
    sup.git(project.workspace, "update-ref", "refs/remotes/origin/main", "HEAD")


def _set_flow(project: sup.Project, path: str, **step) -> None:
    flow = json.loads((project.workspace / path).read_text(encoding="utf-8"))
    flow["steps"][0].update(step)
    sup._put(project.workspace / path, json.dumps(flow, indent=2) + "\n")


def test_a_step_that_reads_the_same_while_claimed_and_done_is_committed(
        install, tmp_path, monkeypatch):
    # covers: ACD-600c-3
    # angle: boundary
    """Two requirements, one done by this run: in_progress with the claim and afterwards."""
    project = _project(install, tmp_path, monkeypatch, sibling="todo")
    _set_flow(project, cp.FLOW, implements=[cp.BUILT, cp.SIBLING])
    made = cp.generator(project.workspace)
    assert made.returncode == 0, made.stdout + made.stderr
    _commit_as_main(project)

    assert sup.start(project).status == "waiting_host", project.record().failure

    flow = json.loads(cp.in_head(project, cp.FLOW))
    assert flow["steps"][0]["impl_status"] == "in_progress"
    assert {cp.FLOW, cp.INDEX} <= cp.commit_paths(project)
    cp.assert_truth_is_current(project)


def test_what_the_store_was_already_behind_on_is_not_committed(install, tmp_path, monkeypatch):
    # covers: ACD-600c-3
    # angle: boundary
    project = _project(install, tmp_path, monkeypatch)
    _set_flow(project, cp.OTHER_FLOW, impl_status="not_started")
    _commit_as_main(project)
    stale = (project.workspace / cp.OTHER_FLOW).read_bytes()

    assert sup.start(project).status == "waiting_host", project.record().failure

    assert cp.OTHER_FLOW not in cp.commit_paths(project)
    assert cp.FLOW in cp.commit_paths(project)
    assert (project.workspace / cp.OTHER_FLOW).read_bytes() == stale


def test_a_generator_that_fails_only_with_the_done_mark_stops_the_run(
        install, tmp_path, monkeypatch):
    # covers: ACD-600c-3
    # angle: failure
    project = _project(install, tmp_path, monkeypatch)
    sup._put(project.workspace / _GENERATOR, (
        "import pathlib, sys\n"
        f"record = pathlib.Path({cp.path_of(cp.BUILT)!r}).read_text(encoding='utf-8')\n"
        "sys.exit('cannot derive a done record' if 'work_status: done' in record else 0)\n"))
    _commit_as_main(project)

    assert sup.start(project).status == "failed"

    failure = project.record().failure
    assert (failure.node, failure.code, failure.restartable) == (
        "mark_done", "product_truth_generate_failed", True)
    assert "cannot derive a done record" in failure.remedy
    assert cp.committed(project) == [] and project.requirement()["work_status"] == "in_progress"


def test_a_final_failure_names_what_it_took_back_and_what_it_left(
        install, tmp_path, monkeypatch):
    # covers: ACD-600c-3
    # angle: failure
    project = _project(install, tmp_path, monkeypatch)
    from kernel.graphs import runtime
    from kernel.graphs.build_run.request import StageStop

    parent = project.workspace / cp.path_of(cp.PARENT)
    real_record = runtime.record_step

    def record(store, run_id, node, *args, **kwargs):
        if node != "mark_done" or kwargs.get("outcome") == "failed":  # the failure's own record
            return real_record(store, run_id, node, *args, **kwargs)
        parent.write_bytes(parent.read_bytes() + b"# mine\n")
        raise StageStop("mark_done", kind="crashed", code="stopped_here", restartable=False,
                        remedy="stopped by the test")

    monkeypatch.setattr(runtime, "record_step", record)

    assert sup.start(project).status == "failed"

    said = project.record().failure.remedy
    assert "The claim is released." in said and "NOT released" not in said, said
    taken, left = said.split("Taken back: ")[1].split("Changed by someone else, so left as it is: ")
    for path in (cp.path_of(cp.BUILT), cp.path_of(cp.GOAL), cp.FLOW, cp.INDEX):
        assert path in taken and path not in left, said
    assert cp.path_of(cp.PARENT) in left and cp.path_of(cp.PARENT) not in taken, said
    assert f"{cp.path_of(cp.PARENT)} still reads done" in left, said
    assert parent.read_bytes().endswith(b"# mine\n")
    assert project.requirement()["work_status"] == "todo"


@pytest.mark.parametrize("fault", ["generator", "roll_up"])
def test_what_the_done_mark_could_not_do_reaches_the_person(
        install, tmp_path, monkeypatch, fault):
    # covers: ACD-600c-3
    # angle: failure
    project = _project(install, tmp_path, monkeypatch)
    from kernel.graphs.build_run import scripts

    if fault == "generator":
        sup._put(project.workspace / _GENERATOR, "raise SystemExit('the store is broken')\n")
        _commit_as_main(project)
        expected = ("product-truth files were not updated", "the store is broken")
    else:
        real_call = scripts.call

        def call(env, node, script, arguments, **options):
            done = real_call(env, node, script, arguments, **options)
            if "mark_done" in arguments and node == "mark_done":
                done.answer["parents"]["error"] = "OSError: the roll-up broke"
            return done

        monkeypatch.setattr(scripts, "call", call)
        expected = ("parents may not have been closed", "the roll-up broke")

    assert sup.start(project).status == "waiting_host", project.record().failure

    why = project.record().last_status_change.why
    for words in expected:
        assert words in why, why
    assert "waiting for the pull request to merge" in why
    assert all(words in _body_of(project) for words in expected), _body_of(project)


def test_a_refused_commit_also_says_what_the_done_mark_could_not_do(
        install, tmp_path, monkeypatch):
    # covers: ACD-600c-3
    # angle: failure
    project = _project(install, tmp_path, monkeypatch)
    sup._put(project.workspace / _GENERATOR, "raise SystemExit('the store is broken')\n")
    _commit_as_main(project)
    from kernel.graphs.build_run import scripts
    from kernel.graphs.runtime import CodeStepAnswer

    real_call = scripts.call

    def call(env, node, script, arguments, **options):
        if node != "commit":
            return real_call(env, node, script, arguments, **options)
        answer = {"status": "hook_failed", "reason": "the product truth is stale"}
        return CodeStepAnswer(1, answer, json.dumps(answer), "")

    monkeypatch.setattr(scripts, "call", call)

    assert sup.start(project).status == "failed"

    failure = project.record().failure
    assert failure.node == "commit", failure
    assert "the product truth is stale" in failure.remedy
    assert "product-truth files were not updated" in failure.remedy, failure.remedy
    assert "the store is broken" in failure.remedy


def _body_of(project: sup.Project) -> str:
    """The pull request text the run wrote."""
    (body,) = project.log_root.glob(f"runs/{sup.RUN_ID}/work/pr-body.md")
    return body.read_text(encoding="utf-8")
