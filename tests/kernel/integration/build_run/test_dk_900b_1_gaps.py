"""DK-900b-1: a person's commit around the run's own, and a composite nothing can prove."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.test_dk_900b_1_review import _on_script

pytestmark = pytest.mark.shared_layout_reader

CHILD = {**_answers.RECORD, "id": f"{_answers.AC_ID}-i", "level": "L3", "work_status": "done",
         "covered_by": []}


def _composite(install: Path, base: Path, *, covered: bool) -> sup.Project:
    """A requirement with one finished child, with or without a test that proves it."""
    project = sup.make_project(
        install, base, changes={"covered_by": [CHILD["id"]]}, others=(CHILD,))
    if covered:
        existing = project.workspace / "unit_tests" / "test_existing.py"
        existing.write_text(
            f"def test_existing():\n    # covers: {CHILD['id']}\n    assert True\n",
            encoding="utf-8", newline="\n")
        sup.git(project.workspace, "commit", "-q", "-am", "cover the child")
        sup.git(project.workspace, "update-ref", "refs/remotes/origin/main", "HEAD")
    return project


def _person_commits(workspace: Path) -> None:
    sup.git(workspace, "commit", "-q", "--allow-empty", "-m", "mine")


def test_a_commit_a_person_makes_just_before_the_commit_step_is_not_pushed(
        project, monkeypatch):
    # covers: DK-900b-1
    # angle: boundary
    sup.scenario(project, monkeypatch)
    _on_script(monkeypatch, "COMMIT", before=lambda: _person_commits(project.workspace))

    assert sup.start(project).status == "failed"

    failure = project.record().failure
    assert (failure.node, failure.code, failure.restartable) == ("commit", "head_moved", False)
    assert [call["step"] for call in project.step_calls()] == ["commit_changes"]


@pytest.mark.parametrize("covered", [False, True])
def test_a_composite_is_built_only_when_its_children_prove_it(
        install, tmp_path, monkeypatch, covered):
    # covers: DK-900b-1
    # angle: failure
    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    project = _composite(install, tmp_path, covered=covered)
    sup.scenario(project, monkeypatch)
    record = (project.workspace / _answers.RECORD_PATH).read_bytes()

    outcome = sup.start(project)

    if covered:
        assert outcome.status == "waiting_host", project.record().failure
        assert project.requirement()["work_status"] == "done"
        return
    failure = project.record().failure
    assert (outcome.status, failure.code) == ("failed", "children_unproven")
    assert CHILD["id"] in failure.remedy and project.calls == []
    assert (project.workspace / _answers.RECORD_PATH).read_bytes() == record, "nothing claimed"


def test_a_done_mark_refused_late_releases_the_claim(install, tmp_path, monkeypatch):
    # covers: DK-900b-1
    # angle: failure
    """The safety net behind the start check, reached by taking the start check away."""
    from kernel.graphs.build_run import preflight

    monkeypatch.delenv("LEAFCUTTER_KERNEL_RUN_ROOT", raising=False)
    project = _composite(install, tmp_path, covered=False)
    sup.scenario(project, monkeypatch)
    monkeypatch.setattr(preflight, "_children_proven", lambda *args: None, raising=False)

    assert sup.start(project).status == "failed"

    failure = project.record().failure
    assert (failure.code, failure.restartable) == ("not_done", False)
    assert project.requirement()["work_status"] == "todo"


@pytest.mark.parametrize("amended", [True, False])
def test_only_the_merge_the_catch_up_made_is_pushed(project, monkeypatch, amended):
    # covers: DK-900b-1
    # angle: boundary
    from kernel.graphs.runtime import CodeStepAnswer

    ws = project.workspace

    def catch_up() -> CodeStepAnswer:
        ours = project.head()
        tip = sup.git(ws, "commit-tree", "origin/main^{tree}", "-p", "origin/main",
                      "-m", "theirs").strip()
        sup.git(ws, "update-ref", "refs/remotes/origin/main", tip)
        sup.git(ws, "merge", "-q", "--no-ff", "--no-edit", "origin/main")
        made, tree = project.head(), sup.git(ws, "rev-parse", "HEAD^{tree}").strip()
        if amended:
            (ws / "scripts" / "mine.py").write_text("# mine\n", encoding="utf-8")
            sup.git(ws, "add", "scripts/mine.py")
            sup.git(ws, "commit", "-q", "--amend", "--no-edit")
        answer = {
            "answer_version": 1, "status": "merged", "reason_code": None, "reason": None,
            "judged_against": tip, "head_before": ours, "merge_sha": made,
            "merge_commits": [made], "deleted_shared_content": [], "conflicted_files": [],
            "check_sources_changed": [],
            "audit": {"compared_against": tip, "files_differing": 0, "result_tree": tree,
                      "shared_tree": tree}}
        return CodeStepAnswer(0, answer, json.dumps(answer), "")

    sup.scenario(project, monkeypatch)
    _on_script(monkeypatch, "SYNC", instead=catch_up)

    outcome = sup.start(project)

    if amended:
        assert outcome.status == "failed" and project.step_calls("open_pr") == []
        assert project.record().failure.code == "head_moved"
    else:
        assert outcome.status == "waiting_host", project.record().failure


def test_an_amended_merge_is_not_taken_over_from_a_killed_process(project):
    # covers: DK-900b-1
    # angle: boundary
    """Without the step's answer only the merge's content can show who made it."""
    from kernel.graphs.build_run import delivery_steps

    ws = project.workspace
    sup.git(ws, "checkout", "-q", "-b", "main-moved")
    sup.git(ws, "commit", "-q", "--allow-empty", "-m", "theirs")
    sup.git(ws, "update-ref", "refs/remotes/origin/main", "HEAD")
    sup.git(ws, "checkout", "-q", _answers.BRANCH)
    _person_commits(ws)
    mine = project.head()
    sup.git(ws, "merge", "-q", "--no-ff", "--no-edit", "origin/main")
    assert delivery_steps._merged_by_catch_up(ws, mine)
    (ws / "scripts" / "mine.py").write_text("# mine\n", encoding="utf-8")
    sup.git(ws, "add", "scripts/mine.py")
    sup.git(ws, "commit", "-q", "--amend", "--no-edit")

    assert not delivery_steps._merged_by_catch_up(ws, mine)
