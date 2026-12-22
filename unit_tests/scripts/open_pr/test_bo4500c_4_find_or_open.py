"""
MODULE: unit_tests/scripts/open_pr/test_bo4500c_4_find_or_open.py
GOAL: BO-4500c-4 - the shared review step reuses the open review for the branch, or opens exactly
    one from the caller's title and body file, says opened only once a read-back finds the review,
    and never merges, closes, readies, drafts or edits a review.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_support as S  # noqa: E402

_MUTATING_PR = ("merge", "close", "reopen", "ready", "edit", "comment", "review", "lock")
_FORBIDDEN_CREATE_OPTIONS = ("--fill", "--fill-first", "--fill-verbose", "--web", "--editor", "--draft",
                             "--auto", "--body", "-b", "-d", "-w", "-f", "-e")


def _with_review(tmp_path: Path) -> S.World:
    world = T.make_world(tmp_path)
    world.set_state(existing_prs=[T.review(42)])
    return world


def test_open_review_for_the_head_is_reused_with_number_and_address(tmp_path):
    # covers: BO-4500c-4
    # angle: criterion
    world = _with_review(tmp_path)
    ans = S.run_answer(world)
    assert ans["status"] == "reused", ans
    assert ans["pr_number"] == 42, ans
    assert ans["pr_url"] == "https://github.com/octo/demo/pull/42", ans
    assert ans["path_used"] is None, ans


def test_reuse_creates_no_second_review(tmp_path):
    # covers: BO-4500c-4
    # angle: discrimination
    world = _with_review(tmp_path)
    ans = S.run_answer(world)
    assert ans["status"] == "reused", ans
    assert T.creations(world) == []
    state = world.state()
    assert state["created"] == []
    assert [p["number"] for p in state["existing_prs"] if p["headRefName"] == S.BRANCH] == [42]
    kinds = world.kinds()
    assert "list" in kinds and "create" not in kinds, kinds


def test_reuse_leaves_title_and_description_of_the_review_untouched(tmp_path):
    # covers: BO-4500c-4
    # angle: criterion
    world = _with_review(tmp_path)
    ans = S.run_answer(world, argv=world.argv(title="A different title"))
    assert ans["status"] == "reused", ans
    review = world.state()["existing_prs"][0]
    assert (review["title"], review["body"]) == ("Existing title", "Existing body")
    assert T.gh_calls(world, "pr", "edit") == []
    assert not [a for a in T.gh_calls(world, "api") if "PATCH" in a or "PUT" in a]


def test_creation_passes_head_base_title_and_body_file_exactly_once(tmp_path):
    # covers: BO-4500c-4
    # angle: criterion
    world = T.make_world(tmp_path)
    argv = world.argv(title="Add widget export")
    body = Path(argv[argv.index("--body-file") + 1])
    ans = S.run_answer(world, argv=argv)
    assert ans["status"] == "opened" and ans["path_used"] == "cli", ans
    creates = T.gh_calls(world, "pr", "create")
    assert len(creates) == 1, creates
    call = creates[0]
    assert T.option_value(call, "--head", "-H") == S.BRANCH, call
    assert T.option_value(call, "--base", "-B") == "main", call
    assert T.option_value(call, "--title", "-t") == "Add widget export", call
    assert Path(T.option_value(call, "--body-file", "-F")).resolve() == body.resolve(), call
    assert body.read_text() == T.BODY_TEXT
    assert not [a for a in call if a in _FORBIDDEN_CREATE_OPTIONS], call
    assert len(T.creations(world)) == 1


def test_opened_is_answered_only_after_the_readback_finds_the_review(tmp_path):
    # covers: BO-4500c-4
    # angle: discrimination
    world = T.make_world(tmp_path, "disagree")
    T.install_disagreeing_gh(world)
    ans = S.run_answer(world, env=world.env({"GH_FAKE_MODE": "reply99_lists61"}))
    assert ans["status"] == "opened", ans
    assert ans["pr_number"] == 61, ans
    never = T.make_world(tmp_path, "never")
    T.install_disagreeing_gh(never)
    other = S.run_answer(never, env=never.env({"GH_FAKE_MODE": "never_listed"}))
    assert other["status"] != "opened", other
    assert (other["status"], other["reason_code"]) == ("failed", "step_unconfirmed"), other
    assert other["pr_number"] is None, other


def _fixtures(tmp_path: Path) -> list[S.World]:
    opened = T.make_world(tmp_path, "opened")
    rest = T.make_world(tmp_path, "rest")
    rest.set_state(emu_block=True)
    reused = T.make_world(tmp_path, "reused")
    reused.set_state(existing_prs=[T.review(42)])
    refused = T.make_world(tmp_path, "refused")
    refused.checkout("main")
    failed = T.make_world(tmp_path, "failed")
    failed.set_state(list_error="gh: boom\n")
    return [opened, rest, reused, refused, failed]


def test_no_path_merges_closes_readies_or_auto_merges_a_review(tmp_path):
    # covers: BO-4500c-4
    # angle: criterion
    worlds = _fixtures(tmp_path)
    statuses = [S.run_answer(w)["status"] for w in worlds]
    assert statuses == ["opened", "opened", "reused", "refused", "failed"], statuses
    for world in worlds:
        for argv in (c["argv"] for c in world.calls() if c["tool"] == "gh"):
            assert not (argv[:1] == ["pr"] and argv[1:2] and argv[1] in _MUTATING_PR), argv
            assert "--auto" not in argv and "--draft" not in argv, argv
            if argv[:1] == ["api"]:
                method = T.option_value(argv, "-X", "--method")
                assert method in (None, "GET") or (method == "POST" and "/pulls" in " ".join(argv)), argv
        assert len(world.state()["created"]) <= 1  # the EMU path tries the CLI first, so calls may be two
        assert len([a for a in T.gh_calls(world, "api") if "POST" in a]) <= 1


def test_open_pr_cli_opens_a_review_end_to_end(tmp_path):
    # covers: BO-4500c-4
    # angle: reachability
    world = T.make_world(tmp_path)
    result = world.run()
    ans = S.answer_of(result)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert ans["status"] == "opened", ans
    created = world.state()["created"]
    assert len(created) == 1, created
    assert (ans["pr_number"], ans["pr_url"]) == (created[0]["number"], created[0]["url"]), ans
    assert T.remote_ref(world) == T.head_sha(world)
