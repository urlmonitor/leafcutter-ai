"""
MODULE: unit_tests/scripts/sync_with_main/test_bo4500d_2_refusals_before_merge.py
GOAL: BO-4500d-2-i (protected line, detached head, remote default branch), -2-ii (dirty tree,
    untracked clash), -2-iv (checks not installed), -2-v (unrelated history): each is refused
    before any merge, with the repository exactly as it was.
BUSINESS CONTEXT: Real repositories and the real step as a subprocess. The default branch is read
    from origin, never hard-coded; a dirty tree is refused, never stashed.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _sync_step_support as S  # noqa: E402

UNCHANGED = ("head", "merge_head", "index", "status", "files", "stash")


def _same(before: dict, after: dict) -> None:
    for key in UNCHANGED:
        assert after[key] == before[key], key


# ---- BO-4500d-2-i ------------------------------------------------------------------------------

def test_workspace_on_main_is_refused_naming_main(tmp_path):
    # covers: BO-4500d-2-i
    # angle: reachability
    """Wrong versions caught: drop the protected-branch condition; a gate that always allows."""
    answer = S.sc_refused_main(tmp_path).run()
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_protected_branch", answer.ans
    assert "main" in answer["reason"]


def test_protected_refusal_leaves_head_index_tree_and_no_merge(tmp_path):
    # covers: BO-4500d-2-i
    # angle: failure
    """Nothing moves, including the local origin ref (the refusal is made before the fetch)."""
    w = S.sc_refused_main(tmp_path)
    before = w.snapshot()
    assert w.run()["reason_code"] == "policy_protected_branch"
    assert w.snapshot() == before and w.merge_head() is None


def test_default_branch_trunk_is_refused_without_a_local_setting(tmp_path):
    # covers: BO-4500d-2-i
    # angle: discrimination
    """Wrong versions caught: main as the only protected name; read the default from a local setting."""
    w = S.World(tmp_path, default="trunk")
    w.seed({"t.txt": "t\n"}, "T1")
    w.sh("checkout", "trunk")
    w.sh("remote", "set-head", "origin", "-d")
    assert S.git(w.ws, "rev-parse", "-q", "--verify", "refs/remotes/origin/HEAD", check=False).returncode != 0
    answer = w.run()
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_protected_branch", answer.ans
    assert "trunk" in answer["reason"]


def test_shared_line_follows_the_remote_default_branch(tmp_path):
    # covers: BO-4500d-2-i
    # angle: discrimination
    """Wrong version caught: hard-code origin/main as the shared line."""
    w = S.World(tmp_path, default="trunk")
    w.seed({"t.txt": "from trunk\n"}, "T1")
    w.commit({"own.txt": "own\n"}, "F1")
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert answer["shared_line"] == "origin/trunk"
    assert w.show("HEAD", "t.txt") == "from trunk\n"


def test_detached_head_is_refused_as_on_no_branch(tmp_path):
    # covers: BO-4500d-2-i
    # angle: criterion
    """Wrong version caught: drop the detached-head condition."""
    w = S.sc_merged(tmp_path)
    w.sh("checkout", "--detach")
    answer = w.run()
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_detached_head", answer.ans
    assert "no branch" in answer["reason"].lower()


def test_branch_named_main_followup_is_not_protected(tmp_path):
    # covers: BO-4500d-2-i
    # angle: discrimination
    """Wrong version caught: match the protected name by prefix."""
    answer = S.sc_merged(tmp_path, branch="main-followup").run()
    assert answer["status"] == "merged", answer.ans


def test_unreadable_default_branch_is_refused_without_fallback_to_main(tmp_path):
    # covers: BO-4500d-2-i
    # angle: discrimination
    """Wrong version caught: fall back to main when origin reports no default branch."""
    w = S.sc_merged(tmp_path)
    w.sh("remote", "set-head", "origin", "-d")
    rules = [{"sub": ["ls-remote"], "action": "empty"}, {"sub": ["remote"], "has_any": ["show"], "action": "empty"}]
    answer = w.run(wrapper=S.Wrapper(tmp_path, rules))
    assert answer["status"] == "refused" and answer["reason_code"] == "step_default_branch_unreadable", answer.ans
    reason = answer["reason"].lower()
    assert "default branch" in reason and "origin" in reason and "could not be read" in reason


def test_unreadable_default_branch_leaves_no_merge_in_progress(tmp_path):
    # covers: BO-4500d-2-i
    # angle: failure
    """The refusal leaves HEAD and the merge state as they were."""
    w = S.sc_merged(tmp_path)
    w.sh("remote", "set-head", "origin", "-d")
    before = w.head()
    rules = [{"sub": ["ls-remote"], "action": "empty"}, {"sub": ["remote"], "has_any": ["show"], "action": "empty"}]
    assert w.run(wrapper=S.Wrapper(tmp_path, rules))["reason_code"] == "step_default_branch_unreadable"
    assert w.merge_head() is None and w.head() == before


# ---- BO-4500d-2-ii -----------------------------------------------------------------------------

def test_unstaged_change_is_refused_naming_the_path(tmp_path):
    # covers: BO-4500d-2-ii
    # angle: reachability
    """Wrong versions caught: drop the unstaged-change condition; a gate that always allows."""
    w = S.sc_merged(tmp_path)
    w.write({"src/a.py": "edited\n"})
    answer = w.run()
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_dirty_tree", answer.ans
    assert "src/a.py" in answer["reason"]


def test_dirty_refusal_does_not_stash_or_touch_anything(tmp_path):
    # covers: BO-4500d-2-ii
    # angle: discrimination
    """Wrong versions caught: stash the change to get past the check; clean the working tree."""
    w = S.sc_merged(tmp_path)
    w.write({"src/a.py": "edited\n"})
    before = w.snapshot()
    assert w.run()["reason_code"] == "policy_dirty_tree"
    after = w.snapshot()
    _same(before, after)
    assert (w.ws / "src" / "a.py").read_text() == "edited\n" and after["stash"] == "" and after["merge_head"] is None


def test_staged_change_is_refused_and_stays_staged(tmp_path):
    # covers: BO-4500d-2-ii
    # angle: discrimination
    """Wrong versions caught: drop the staged-change condition; reset the index."""
    w = S.sc_merged(tmp_path)
    w.write({"src/b.py": "staged edit\n"})
    w.stage("src/b.py")
    answer = w.run()
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_dirty_tree", answer.ans
    assert "src/b.py" in answer["reason"]
    assert "src/b.py" in S.out(w.ws, "diff", "--cached", "--name-only").splitlines()


def test_unrelated_untracked_file_does_not_stop_the_catch_up(tmp_path):
    # covers: BO-4500d-2-ii
    # angle: criterion
    """Wrong version caught: refuse on every untracked file."""
    w = S.sc_merged(tmp_path)
    w.write({"notes.txt": "my notes\n"})
    answer = w.run()
    assert answer["status"] == "merged", answer.ans


def test_untracked_file_is_left_untracked_with_same_content(tmp_path):
    # covers: BO-4500d-2-ii
    # angle: criterion
    """Wrong version caught: clean untracked files."""
    w = S.sc_merged(tmp_path)
    w.write({"notes.txt": "my notes\n"})
    assert w.run()["status"] == "merged"
    assert (w.ws / "notes.txt").read_text() == "my notes\n"
    assert "?? notes.txt" in S.out(w.ws, "status", "--porcelain").splitlines()


def test_untracked_file_in_the_way_of_the_merge_is_named(tmp_path):
    # covers: BO-4500d-2-ii
    # angle: discrimination
    """Wrong versions caught: a generic merge failure instead of naming the clash; a gate that always allows."""
    w = S.sc_merged(tmp_path)
    w.seed({"docs/new.md": "from main\n"}, "M2 adds docs/new.md")
    w.write({"docs/new.md": "mine, different\n"})
    answer = w.run()
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_untracked_in_the_way", answer.ans
    assert "docs/new.md" in answer["reason"]


def test_untracked_clash_refusal_precedes_any_merge(tmp_path):
    # covers: BO-4500d-2-ii
    # angle: failure
    """The clashing file is untouched and no merge was started."""
    w = S.sc_merged(tmp_path)
    w.seed({"docs/new.md": "from main\n"}, "M2 adds docs/new.md")
    w.write({"docs/new.md": "mine, different\n"})
    assert w.run()["reason_code"] == "policy_untracked_in_the_way"
    assert (w.ws / "docs" / "new.md").read_text() == "mine, different\n" and w.merge_head() is None


# ---- BO-4500d-2-iv -----------------------------------------------------------------------------

def _no_checks(tmp_path, variant):
    w = S.sc_merged(tmp_path / variant, branch="feature/x")
    if variant == "missing":
        w.install_hook(None)
    else:
        empty = tmp_path / variant / "empty-hooks"
        empty.mkdir(parents=True)
        w.sh("config", "core.hooksPath", str(empty))
    return w


def test_no_installed_checks_is_refused(tmp_path):
    # covers: BO-4500d-2-iv
    # angle: reachability
    """Wrong versions caught: drop the installed-checks condition; ignore core.hooksPath."""
    for variant in ("missing", "hookspath"):
        answer = _no_checks(tmp_path, variant).run()
        assert answer["status"] == "refused" and answer["reason_code"] == "policy_checks_not_installed", (variant, answer.ans)
        assert "not installed" in answer["reason"].lower(), variant


def test_unchecked_refusal_leaves_head_and_no_merge(tmp_path):
    # covers: BO-4500d-2-iv
    # angle: failure
    """The refusal precedes the merge."""
    for variant in ("missing", "hookspath"):
        w = _no_checks(tmp_path, variant)
        before = w.head()
        assert w.run()["reason_code"] == "policy_checks_not_installed", variant
        assert w.head() == before and w.merge_head() is None, variant


def test_up_to_date_workspace_without_checks_is_not_refused(tmp_path):
    # covers: BO-4500d-2-iv
    # angle: discrimination
    """Wrong version caught: put the installed-checks condition in the early refusal group."""
    answer = S.sc_up_to_date(tmp_path, hook=None).run()
    assert answer["status"] == "up_to_date", answer.ans


# ---- BO-4500d-2-v ------------------------------------------------------------------------------

def _orphan(tmp_path) -> S.World:
    w = S.World(tmp_path)
    w.m1 = w.seed({"src/b.py": "b1\n"}, "M1")
    w.sh("checkout", "--orphan", "orphan/x")
    w.sh("rm", "-rf", "--quiet", ".")
    w.write({"readme.md": "orphan\n"})
    w.stage("readme.md")
    w.sh("commit", "--no-verify", "-m", "orphan root")
    return w


def test_unrelated_history_is_refused_naming_both_lines(tmp_path):
    # covers: BO-4500d-2-v
    # angle: reachability
    """Wrong versions caught: pass allow-unrelated-histories to the merge; a gate that always allows."""
    answer = _orphan(tmp_path).run()
    assert answer["status"] == "refused" and answer["reason_code"] == "policy_unrelated_history", answer.ans
    assert "orphan/x" in answer["reason"] and "origin/main" in answer["reason"]
    assert "share no commit" in answer["reason"] or "no commit in common" in answer["reason"]


def test_unrelated_refusal_leaves_everything_as_before(tmp_path):
    # covers: BO-4500d-2-v
    # angle: failure
    """HEAD, index and working tree are unchanged and no merge was started (the fetch may move the local ref)."""
    w = _orphan(tmp_path)
    before = w.snapshot()
    assert w.run()["reason_code"] == "policy_unrelated_history"
    _same(before, w.snapshot())
    assert w.merge_head() is None


def test_unrelated_refusal_carries_the_fetched_tip(tmp_path):
    # covers: BO-4500d-2-v
    # angle: criterion
    """judged_against is origin's tip as fetched in this call, not null."""
    w = _orphan(tmp_path)
    answer = w.run()
    assert answer["reason_code"] == "policy_unrelated_history", answer.ans
    assert answer["judged_against"] == w.tip()
