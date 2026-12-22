"""
MODULE: unit_tests/scripts/open_pr/test_bo4500c_3_send_branch.py
GOAL: BO-4500c-3 - the shared review step sends the workspace's own branch (never forced), refuses
    main, master and the default branch the repository itself reports, and settles the review's
    base from the caller or from that reported default (never an assumed main). The REAL step runs
    as a subprocess against a real bare origin; only gh is a stand-in.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_support as S  # noqa: E402

_FORCE = ("--force", "-f", "--mirror", "--delete", "--prune")
_ALLOWED_REFSPECS = (S.BRANCH, f"{S.BRANCH}:{S.BRANCH}", f"refs/heads/{S.BRANCH}:refs/heads/{S.BRANCH}",
                     f"HEAD:refs/heads/{S.BRANCH}", f"HEAD:{S.BRANCH}")


def test_push_sets_upstream_and_is_never_forced(tmp_path):
    # covers: BO-4500c-3
    # angle: criterion
    world = T.make_world(tmp_path, default=T.TRUNK)
    ans = S.run_answer(world)
    assert ans["status"] == "opened", ans
    pushes = [a for a in T.git_calls(world) if a[:1] == ["push"]]
    assert len(pushes) == 1, pushes
    argv = pushes[0]
    assert "--set-upstream" in argv or "-u" in argv, argv
    assert not any(a in _FORCE or a.startswith("--force-with-lease") or a.startswith("+") for a in argv), argv
    positional = [a for a in argv[1:] if not a.startswith("-")]
    assert positional[0] == "origin" and len(positional) == 2, argv
    assert positional[1] in _ALLOWED_REFSPECS, argv


def test_remote_branch_points_at_the_workspace_head_after_the_call(tmp_path):
    # covers: BO-4500c-3
    # angle: criterion
    world = T.make_world(tmp_path, default=T.TRUNK)
    assert T.remote_ref(world) == ""
    ans = S.run_answer(world)
    assert ans["status"] == "opened", ans
    listed = T.git(world, "ls-remote", "--heads", str(world.bare), f"refs/heads/{S.BRANCH}").stdout.split()
    assert listed == [T.head_sha(world), f"refs/heads/{S.BRANCH}"], listed


def test_answer_names_head_and_the_trunk_base(tmp_path):
    # covers: BO-4500c-3
    # angle: criterion
    world = T.make_world(tmp_path, default=T.TRUNK)
    ans = S.run_answer(world)
    assert ans["status"] == "opened", ans
    assert ans["head"] == S.BRANCH, ans
    assert ans["base"] == T.TRUNK, ans


@pytest.mark.parametrize("branch", ["main", "master", T.TRUNK])
def test_workspace_on_a_protected_branch_is_refused_policy_protected_branch(tmp_path, branch):
    # covers: BO-4500c-3
    # angle: discrimination
    world = T.make_world(tmp_path, default=T.TRUNK)
    if branch == "master":
        T.git(world, "checkout", "-q", "-b", "master", "main")
    else:
        world.checkout(branch)
    ans = S.run_answer(world)
    assert ans["status"] == "refused", ans
    assert ans["reason_code"] == "policy_protected_branch", ans
    assert branch in ans["reason"], ans
    assert ans["head"] == branch, ans


@pytest.mark.parametrize("branch", ["main", "master", T.TRUNK])
def test_protected_refusal_sends_nothing_and_opens_no_review(tmp_path, branch):
    # covers: BO-4500c-3
    # angle: discrimination
    world = T.make_world(tmp_path, default=T.TRUNK)
    if branch == "master":
        T.git(world, "checkout", "-q", "-b", "master", "main")
    else:
        world.checkout(branch)
    refs_before = world.origin_refs()
    ans = S.run_answer(world)
    assert ans["reason_code"] == "policy_protected_branch", ans
    T.assert_nothing_sent_no_review(world, refs_before)


def test_main_is_refused_even_when_no_one_reports_it_as_the_default(tmp_path):
    # covers: BO-4500c-3
    # angle: discrimination
    # Remote AND hosting service both report trunk, so only the fixed main entry can refuse main.
    world = T.make_world(tmp_path, default=T.TRUNK)
    world.set_state(default_branch=T.TRUNK)
    world.checkout("main")
    refs_before = world.origin_refs()
    ans = S.run_answer(world)
    assert ans["status"] == "refused", ans
    assert ans["reason_code"] == "policy_protected_branch", ans
    T.assert_nothing_sent_no_review(world, refs_before)


def test_protected_set_follows_the_default_branch_each_repository_reports(tmp_path):
    # covers: BO-4500c-3
    # angle: discrimination
    trunk_repo = T.make_world(tmp_path, "trunk_repo", default=T.TRUNK)
    main_repo = T.make_world(tmp_path, "main_repo", default="main")
    trunk_repo.checkout(T.TRUNK)
    first = S.run_answer(trunk_repo)
    assert (first["status"], first["reason_code"]) == ("refused", "policy_protected_branch"), first
    trunk_repo.checkout("main")
    assert S.run_answer(trunk_repo)["reason_code"] == "policy_protected_branch"
    main_repo.checkout("main")
    assert S.run_answer(main_repo)["reason_code"] == "policy_protected_branch"
    T.branch_ahead_of(main_repo, T.TRUNK, "main")
    delivered = S.run_answer(main_repo)
    assert delivered["status"] == "opened", delivered
    assert delivered["head"] == T.TRUNK and delivered["base"] == "main", delivered


@pytest.mark.parametrize("emu", [False, True], ids=["cli", "rest"])
def test_named_base_is_passed_through_to_review_creation(tmp_path, emu):
    # covers: BO-4500c-3
    # angle: criterion
    world = T.make_world(tmp_path, default=T.TRUNK)
    T.git(world, "branch", "release/2.0", "main")
    T.push_branch(world, "release/2.0")
    world.set_state(emu_block=emu)
    ans = S.run_answer(world, extra=["--base", "release/2.0"])
    assert ans["status"] == "opened", ans
    assert ans["base"] == "release/2.0", ans
    assert ans["path_used"] == ("rest" if emu else "cli"), ans
    created = world.state()["created"]
    assert len(created) == 1 and created[0]["baseRefName"] == "release/2.0", created
    assert created[0]["via"] == ("rest" if emu else "cli")


def test_base_without_a_named_one_is_the_repository_default_never_main(tmp_path):
    # covers: BO-4500c-3
    # angle: discrimination
    world = T.make_world(tmp_path, default=T.TRUNK)
    world.write_install_config({"default_branch": "main"})
    ans = S.run_answer(world)
    assert ans["status"] == "opened", ans
    created = world.state()["created"]
    assert [c["baseRefName"] for c in created] == [T.TRUNK], created
    bases = [T.option_value(a, "--base", "-B") for a in T.gh_calls(world, "pr", "create")]
    assert bases == [T.TRUNK], bases
    assert ans["base"] == T.TRUNK, ans


def test_push_lands_on_a_real_bare_remote_and_the_ref_is_read_back(tmp_path):
    # covers: BO-4500c-3
    # angle: real_artifact
    world = T.make_world(tmp_path, default=T.TRUNK)
    sha = T.head_sha(world)
    ans = S.run_answer(world)
    assert ans["status"] == "opened", ans
    assert T.remote_ref(world) == sha
    assert T.git(world, "config", f"branch.{S.BRANCH}.remote").stdout.strip() == "origin"
    assert T.git(world, "config", f"branch.{S.BRANCH}.merge").stdout.strip() == f"refs/heads/{S.BRANCH}"
    assert T.head_sha(world) == sha


def test_open_pr_cli_pushes_and_names_head_and_base_end_to_end(tmp_path):
    # covers: BO-4500c-3
    # angle: reachability
    world = T.make_world(tmp_path, default=T.TRUNK)
    result = world.run()
    ans = S.answer_of(result)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert ans["head"] == S.BRANCH and ans["base"] == T.TRUNK, ans
    assert T.remote_ref(world) == T.head_sha(world)
