"""
MODULE: unit_tests/scripts/sync_with_main/test_bo4500d_2_iii_checks.py
GOAL: BO-4500d-2-iii - the merge commit runs the workspace's own checks and they cannot be switched
    off; a refused check records no commit, leaves the merge in progress, and a second call after a
    fix continues it.
BUSINESS CONTEXT: The fixture check is a real git pre-commit hook that fails with the output
    format pre-commit prints ("hook id", "exit code", the message). Requests to skip it (SKIP,
    core.hooksPath through git's environment, PRE_COMMIT_ALLOW_NO_CONFIG) arrive in the step's
    environment and must be ignored and named in skip_request_ignored.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _sync_step_support as S  # noqa: E402

CHECK_ID = "fixture-allowlist-check"


def _fix(w: S.World) -> None:
    """The fix a person makes: allow bad.txt in the branch-own .allowlist and stage that only."""
    w.write({".allowlist": "ok.txt\nbad.txt\n"})
    w.stage(".allowlist")


def _hook_failed(tmp_path) -> tuple[S.World, S.Run]:
    w = S.sc_hook_failed(tmp_path)
    return w, w.run()


def test_refused_check_records_no_merge_commit(tmp_path):
    # covers: BO-4500d-2-iii
    # angle: reachability
    """Wrong versions caught: commit with --no-verify; record the commit after a refused check."""
    w, answer = _hook_failed(tmp_path)
    assert answer["status"] == "hook_failed", answer.ans
    assert w.head() == w.f1 and len(w.parents()) == 1
    assert int(S.out(w.ws, "rev-list", "--count", "--merges", "HEAD")) == 0
    assert w.hook_lines() == 1, "the check must have run"


def test_hook_failed_answer_names_check_file_and_output(tmp_path):
    # covers: BO-4500d-2-iii
    # angle: criterion
    """hook_name, failing_files and hook_output come from the check's real output."""
    _w, answer = _hook_failed(tmp_path)
    assert answer["reason_code"] == "check_failed"
    assert answer["hook_name"] == CHECK_ID
    assert answer["failing_files"] == ["bad.txt"]
    assert "bad.txt is not allowed" in answer["hook_output"]


def test_merge_stays_in_progress_with_main_changes_present(tmp_path):
    # covers: BO-4500d-2-iii
    # angle: discrimination
    """Wrong version caught: abort the merge after a refused check."""
    w, answer = _hook_failed(tmp_path)
    assert answer["merge_in_progress"] is True
    assert w.merge_head() == w.m1 and (w.ws / "bad.txt").is_file()


def test_step_does_not_edit_the_refused_file(tmp_path):
    # covers: BO-4500d-2-iii
    # angle: criterion
    """bad.txt is byte-identical to origin's version."""
    w, answer = _hook_failed(tmp_path)
    assert answer["status"] == "hook_failed", answer.ans
    assert (w.ws / "bad.txt").read_text() == w.bad == S.git(w.origin, "show", "main:bad.txt").stdout


def test_second_call_after_fix_continues_the_merge_and_answers_merged(tmp_path):
    # covers: BO-4500d-2-iii
    # angle: criterion
    """The fix touches only .allowlist; the second call records the two-parent merge."""
    w, _first = _hook_failed(tmp_path)
    _fix(w)
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert w.parents() == [w.f1, w.m1]
    assert answer["merge_in_progress"] is False and w.merge_head() is None


def test_continuation_after_the_allowlist_fix_reports_no_shared_loss(tmp_path):
    # covers: BO-4500d-2-iii
    # angle: discrimination
    """Wrong versions caught: read a branch-own fix as shared loss; audit against the first attempt's tree."""
    w, _first = _hook_failed(tmp_path)
    _fix(w)
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert answer["deleted_shared_content"] == []


def test_merge_commit_holds_bad_txt_unchanged_and_the_staged_allowlist(tmp_path):
    # covers: BO-4500d-2-iii
    # angle: real_artifact
    """Read the real merge commit back: the index was committed, not the first attempt's tree."""
    w, _first = _hook_failed(tmp_path)
    _fix(w)
    assert w.run()["status"] == "merged"
    assert w.show("HEAD", "bad.txt") == w.bad
    assert w.show("HEAD", ".allowlist") == "ok.txt\nbad.txt\n"


def test_skip_environment_request_does_not_switch_the_check_off(tmp_path):
    # covers: BO-4500d-2-iii
    # angle: discrimination
    """Wrong version caught: pass the caller's SKIP variable through to git."""
    w = S.sc_hook_failed(tmp_path)
    answer = w.run(env={"SKIP": CHECK_ID})
    assert answer["status"] == "hook_failed", answer.ans
    assert w.hook_lines() >= 1


def test_hooks_path_and_allow_no_config_requests_do_not_switch_the_check_off(tmp_path):
    # covers: BO-4500d-2-iii
    # angle: discrimination
    """Wrong versions caught: pass core.hooksPath (numbered or GIT_CONFIG_PARAMETERS) or
    PRE_COMMIT_ALLOW_NO_CONFIG through to git. A hooksPath in the repository's own config is not tested."""
    for variant in ("numbered", "parameters", "allow_no_config"):
        w = S.sc_hook_failed(tmp_path / variant)
        empty = tmp_path / variant / "empty-hooks"
        empty.mkdir(parents=True)
        env = {
            "numbered": {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.hooksPath", "GIT_CONFIG_VALUE_0": str(empty)},
            "parameters": {"GIT_CONFIG_PARAMETERS": f"'core.hookspath={empty}'"},
            "allow_no_config": {"PRE_COMMIT_ALLOW_NO_CONFIG": "1"},
        }[variant]
        answer = w.run(env=env)
        assert answer["status"] == "hook_failed", (variant, answer.ans)
        assert w.hook_lines() >= 1, variant


def test_skip_request_ignored_lists_every_dropped_request(tmp_path):
    # covers: BO-4500d-2-iii
    # angle: criterion
    """Wrong versions caught: drop a core.hooksPath or PRE_COMMIT_ALLOW_NO_CONFIG request without listing it."""
    w = S.sc_hook_failed(tmp_path)
    empty = tmp_path / "empty-hooks"
    empty.mkdir()
    env = {"SKIP": CHECK_ID, "PRE_COMMIT_ALLOW_NO_CONFIG": "1", "GIT_CONFIG_COUNT": "1",
           "GIT_CONFIG_KEY_0": "core.hooksPath", "GIT_CONFIG_VALUE_0": str(empty)}
    answer = w.run(env=env)
    assert answer["status"] == "hook_failed", answer.ans
    ignored = answer["skip_request_ignored"]
    for item in (CHECK_ID, "PRE_COMMIT_ALLOW_NO_CONFIG", "core.hooksPath"):
        assert ignored.count(item) == 1, (item, ignored)


def test_skip_request_ignored_names_the_check(tmp_path):
    # covers: BO-4500d-2-iii
    # angle: criterion
    """The check id the caller asked to skip is named."""
    answer = S.sc_hook_failed(tmp_path).run(env={"SKIP": CHECK_ID})
    assert CHECK_ID in answer["skip_request_ignored"], answer.ans


def test_locked_index_is_a_step_refusal_not_hook_failed(tmp_path):
    # covers: BO-4500d-2-iii
    # angle: discrimination
    """Wrong version caught: read a non-zero git exit as a check failure."""
    w = S.sc_merged(tmp_path)
    (w.ws / ".git" / "index.lock").write_text("")
    answer = w.run()
    assert answer["status"] == "refused" and answer["reason_code"] == "step_index_locked", answer.ans
    assert answer["status"] != "hook_failed"


def _install_check(w: S.World, body: str) -> None:
    """Install a workspace pre-commit check that edits the index (the way a real formatter does)."""
    w.install_hook("record")
    hook = w.hooks / "pre-commit"
    hook.write_text("#!/bin/sh\n" + body + "exit 0\n")
    hook.chmod(0o755)


def _lossy_commit(tmp_path) -> tuple[S.World, S.Run, str]:
    """Review M-1: main has b.txt (3 lines) and adds c.txt; the branch has its own commit; the workspace
    check runs `git rm --cached b.txt`, so the committed tree lacks shared content. Returns the pre-call head."""
    w = S.World(tmp_path, files={**S.DEFAULT_FILES, "b.txt": S.lines("b", 3)})
    w.m1 = w.seed({"c.txt": "c\n"}, "M1 adds c.txt")
    w.f1 = w.commit({"src/own.py": "own\n"}, "F1")
    _install_check(w, "git rm -q --cached b.txt\n")
    return w, w.run(), w.f1


def test_check_that_drops_shared_content_from_the_commit_is_refused(tmp_path):
    # covers: BO-4500d-3
    # angle: discrimination
    """Wrong versions caught: audit only the index before the commit; reset the recorded merge commit."""
    w, answer, _before = _lossy_commit(tmp_path)
    assert answer["status"] == "refused", answer.ans
    assert answer["reason_code"] == "step_committed_tree_lost_shared_content", answer.ans
    assert "b.txt" in answer["reason"], answer.ans
    assert answer["merge_sha"] is None and answer["merge_commits"] == [w.head()], answer.ans
    assert w.parents() == [w.f1, w.m1], "HEAD must stay on the recorded merge commit"


def test_lossy_commit_is_listed_in_merge_commits_and_kept(tmp_path):
    # covers: BO-4500d-3
    # angle: criterion
    """merge_commits lists the commit that was recorded, and the step never resets it."""
    w, answer, before = _lossy_commit(tmp_path)
    assert answer["reason_code"] == "step_committed_tree_lost_shared_content", answer.ans
    assert answer["merge_commits"] == [w.head()], answer.ans
    assert w.head() != before and w.parents() == [before, answer["judged_against"]], answer.ans
    assert w.rev("feature/x") == w.head()


def test_lossy_commit_is_never_answered_merged(tmp_path):
    # covers: BO-4500d-3
    # angle: criterion
    """The committed tree lost b.txt (git diff --numstat origin/main HEAD shows 0 3 b.txt): not merged."""
    w, answer, _before = _lossy_commit(tmp_path)
    assert S.out(w.ws, "diff", "--numstat", "origin/main", "HEAD").count("b.txt") == 1
    assert answer["status"] != "merged" and answer["merge_sha"] is None, answer.ans


def test_check_that_edits_the_index_without_loss_still_merges(tmp_path):
    # covers: BO-4500d-3
    # angle: failure
    """Wrong version caught: report the pre-hook index tree as result_tree."""
    w = S.World(tmp_path)
    w.seed({"src/b.py": "b1\n"}, "M1")
    w.commit({"own.txt": "own\n"}, "F1")
    _install_check(w, "echo hook >> own.txt\ngit add own.txt\n")
    answer = w.run()
    assert answer["status"] == "merged", answer.ans
    assert w.show("HEAD", "own.txt") == "own\nhook\n"
    assert answer["audit"].get("result_tree") == S.out(w.ws, "rev-parse", "HEAD^{tree}"), answer.ans
