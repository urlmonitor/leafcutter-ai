"""
MODULE: unit_tests/ac_store/test_acs_1800f_4.py
GOAL: Red tests for ACS-1800f-4 - the writer names files for staging but never stages, commits or
    edits the parent. Fixture: frozen real records ACS-1100a-4 and ACS-1100a-4-i (LF and CRLF)
    committed in a real ``git init`` repository; the real command is run as a subprocess, and the
    process observation is made through the test-owned seam runner.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800f_support import (  # noqa: E402
    CHILD_ID,
    ENDINGS,
    PARENT_ID,
    current_value,
    git,
    make_family,
    record_file,
    repo_rel,
    run_cmd,
    run_seam,
    set_args,
)

IN_PROGRESS = set_args(CHILD_ID, "work_status", "in_progress")


@pytest.mark.parametrize("ending", ENDINGS)
def test_landed_answer_stage_lists_the_record_and_its_parent(tmp_path, ending):
    # covers: ACS-1800f-4
    # angle: reachability
    """AC-1: the real command lands the change; answer.stage is the child's then the parent's repository path."""
    root = make_family(tmp_path, ending, with_git=True)
    proc, answer = run_cmd(root, IN_PROGRESS)
    assert proc.returncode == 0, (proc.returncode, answer)
    assert answer["outcome"] == "landed", answer
    assert answer.get("stage") == [repo_rel(CHILD_ID), repo_rel(PARENT_ID)], answer


@pytest.mark.parametrize("ending", ENDINGS)
def test_writer_neither_stages_nor_commits(tmp_path, ending):
    # covers: ACS-1800f-4
    # angle: discrimination
    """AC-1: index empty and HEAD unchanged after a landed change; the writer starts no process at all.

    Wrong versions caught: stage the named files with git add; commit the change.
    """
    root = make_family(tmp_path, ending, with_git=True)
    head = git(root, "rev-parse", "HEAD")
    log = tmp_path / "processes.jsonl"
    _, answer = run_seam(root, [{"kind": "record_processes", "log": str(log)}], IN_PROGRESS)
    assert answer["outcome"] == "landed", answer
    # Control: the writer named the files it must not stage, so an empty index is not a dead writer's.
    assert answer.get("stage") == [repo_rel(CHILD_ID), repo_rel(PARENT_ID)], answer
    assert git(root, "diff", "--cached", "--name-only").strip() == "", "the writer staged something"
    assert git(root, "rev-parse", "HEAD") == head, "the writer made a commit"
    started = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert started == [], f"the writer started processes for a work_status in_progress change: {started}"
    assert not [s for s in started if s["argv"][:1] == ["git"]]


@pytest.mark.parametrize("ending", ENDINGS)
def test_parent_file_is_byte_identical_after_stage_is_named(tmp_path, ending):
    # covers: ACS-1800f-4
    # angle: real_artifact
    """AC-1: ACS-1100a-4 bytes are equal before and after the stage list names it."""
    root = make_family(tmp_path, ending, with_git=True)
    parent_file = record_file(root, PARENT_ID)
    before = parent_file.read_bytes()
    _, answer = run_cmd(root, IN_PROGRESS)
    assert repo_rel(PARENT_ID) in answer.get("stage", []), f"the parent is not named for staging: {answer}"
    assert parent_file.read_bytes() == before
    assert git(root, "status", "--porcelain", "--", repo_rel(PARENT_ID)).strip() == ""


def _three_non_landed(root: Path, tmp_path: Path, ending: str) -> dict[str, dict]:
    already = current_value(ending, CHILD_ID, "work_status")
    answers = {
        "already_set": run_cmd(root, set_args(CHILD_ID, "work_status", already))[1],
        "refused": run_cmd(root, set_args(CHILD_ID, "no_such_field_xyz", "x"))[1],
        "failed": run_seam(root, [{"kind": "create_temp_copy_eacces"}], IN_PROGRESS)[1],
    }
    return answers


@pytest.mark.parametrize("ending", ENDINGS)
def test_already_set_refused_and_failed_answers_name_no_file_to_stage(tmp_path, ending):
    # covers: ACS-1800f-4
    # angle: discrimination
    """AC-2: already_set, a refused unknown field and a failed write each answer stage == [].

    Wrong version caught: fill stage on a non-landed answer.
    """
    root = make_family(tmp_path, ending, with_git=True)
    answers = _three_non_landed(root, tmp_path, ending)
    assert answers["already_set"]["outcome"] == "already_set", answers["already_set"]
    assert answers["refused"]["outcome"] == "refused_unknown_field", answers["refused"]
    assert answers["failed"]["outcome"] == "failed_write", answers["failed"]
    for name, answer in answers.items():
        assert answer.get("stage") == [], f"{name} answer names files to stage: {answer}"
    # Control: the same record, on the landed path, does name files, so the empty lists are the rule, not a dead writer.
    _, landed = run_cmd(root, IN_PROGRESS)
    assert landed["outcome"] == "landed" and landed.get("stage"), landed


@pytest.mark.parametrize("ending", ENDINGS)
def test_git_index_is_unchanged_after_the_three_non_landed_requests(tmp_path, ending):
    # covers: ACS-1800f-4
    # angle: criterion
    """AC-2: git diff --cached --name-only is empty after the three non-landed requests."""
    root = make_family(tmp_path, ending, with_git=True)
    head = git(root, "rev-parse", "HEAD")
    answers = _three_non_landed(root, tmp_path, ending)
    assert [a["outcome"] for a in answers.values()] == ["already_set", "refused_unknown_field", "failed_write"], answers
    # The record was found for the already_set request, so its parent is named even though nothing is staged.
    assert (answers["already_set"].get("parent") or {}).get("id") == PARENT_ID, answers["already_set"]
    assert git(root, "diff", "--cached", "--name-only").strip() == ""
    assert git(root, "rev-parse", "HEAD") == head
