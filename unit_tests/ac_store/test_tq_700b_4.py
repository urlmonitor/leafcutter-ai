"""TQ-700b-4: the base run names the commit it checked and leaves the workspace as it found it.

Every test drives the DEPLOYED step from the shared reference layout over a real git workspace
(commits B and C, one uncommitted edit, one untracked file) with ``--compare-base``.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _tq700b4_support as S  # noqa: E402


@pytest.mark.shared_layout_reader
def test_base_answer_names_the_full_hash_of_b_clean_and_current_names_c_dirty(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-4
    # angle: criterion
    """Base commit is B's 40-character hash with commit_dirty false; current is C's with true."""
    ws = S.make_workspace(tmp_path / "ws")
    answer, _ = S.compare_answer(shared_reference_layout, ws)
    assert answer["comparable"] is True, (answer.get("reason"), answer.get("cause"))
    base, current = answer["base"], answer["current"]
    assert re.fullmatch(r"[0-9a-f]{40}", str(base["commit"])), base["commit"]
    assert base["commit"] == ws.base_sha, (base["commit"], ws.base_sha)  # not the ref name, not C
    assert base["commit_dirty"] is False, base["commit_dirty"]
    assert current["commit"] == ws.head_sha, (current["commit"], ws.head_sha)
    assert current["commit_dirty"] is True, current["commit_dirty"]
    assert base["commit"] != current["commit"]


@pytest.mark.shared_layout_reader
def test_base_run_uses_the_current_workspaces_interpreter_and_strict_setting(
        shared_reference_layout, tmp_path):
    # covers: TQ-700b-4
    # angle: criterion
    """The checkout of B has no .venv, yet base interpreter (path, version) and strict equal the
    current answer's, and that interpreter is the workspace's own .venv one, not a fallback."""
    ws = S.make_workspace(tmp_path / "ws")
    answer, _ = S.compare_answer(shared_reference_layout, ws)
    base, current = answer["base"], answer["current"]
    expected_path = str(ws.root / ".venv" / "bin" / "python")
    assert current["interpreter"]["path"] == expected_path, current["interpreter"]
    assert current["interpreter_source"] == "venv", current["interpreter_source"]
    assert base["interpreter"]["path"] == current["interpreter"]["path"], (
        base["interpreter"], current["interpreter"])
    assert base["interpreter"]["version"] == current["interpreter"]["version"]
    assert current["interpreter"]["version"], current["interpreter"]
    assert base["strict"] is True and base["strict"] == current["strict"]
    assert base["interpreter_source"] == "venv", base["interpreter_source"]
    # the two runs were judged comparable on these very facts, and the base run really ran
    assert answer["comparable"] is True, (answer.get("reason"), answer.get("differing"))
    assert base["outcome"] == "passed", (base["outcome"], base["reason"])


@pytest.mark.shared_layout_reader
def test_workspace_is_byte_identical_after_the_comparison(shared_reference_layout, tmp_path):
    # covers: TQ-700b-4
    # angle: real_artifact
    """HEAD, src/mod.py, notes.txt, the change listing, index, stash, worktrees, branches and tags
    are all exactly as before (the base tree is materialised outside the workspace)."""
    ws = S.make_workspace(tmp_path / "ws")
    before = S.snapshot(ws)
    assert " M src/mod.py" in before["status"] and "?? notes.txt" in before["status"], before
    answer, _ = S.compare_answer(shared_reference_layout, ws)
    assert answer["comparable"] is True, (answer.get("reason"), answer.get("cause"))
    assert answer["base"]["commit"] == ws.base_sha, answer["base"]["commit"]  # B was really read
    after = S.snapshot(ws)
    assert after["head"] == ws.head_sha
    for key in before:
        assert after[key] == before[key], key
