"""
MODULE: unit_tests/scripts/open_pr/review/test_bo4500c_4_v_repository.py
GOAL: BO-4500c-4-v - the REST creation targets the repository the install configuration names, else
    the owner/name read from origin in every address shape (this repository's own SSH host alias
    included); an origin that names no owner/name is failed + step_repo_unresolved with no REST call;
    a configured repository that is not owner/name is refused policy_account_config_invalid.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # the shared open_pr support modules
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_3_support as T  # noqa: E402
import _bo4500c_4_support as F  # noqa: E402
import _bo4500c_support as S  # noqa: E402

ALIASES = {"github.com-urlmonitor": "github.com"}
ORIGINS = (
    "git@github.com-urlmonitor:acme/widgets.git",
    "https://github.com/acme/widgets.git",
    "https://github.com/acme/widgets",
    "ssh://git@github.com/acme/widgets.git",
)


def _emu_origin(tmp_path: Path, origin: str, name: str) -> S.World:
    return F.origin_world(tmp_path, origin, name, ssh_hosts=ALIASES, create_error=F.EMU_TEXT)


def _rest_target(world: S.World) -> str:
    posts = F.rest_posts(world)
    assert len(posts) == 1, posts
    return posts[0][3]


def test_configured_repository_wins_over_a_fork_pointing_origin(tmp_path):
    # covers: BO-4500c-4-v
    # angle: criterion
    # catches: a step that derives the REST target from origin although the configuration names the repository.
    world = _emu_origin(tmp_path, "git@github.com:someone-else/widgets-fork.git", "fork")
    world.write_install_config({"github_delivery": {"repository": "acme/widgets"}})
    ans = S.run_answer(world)
    assert (ans["status"], ans["path_used"]) == ("opened", "rest"), ans
    assert _rest_target(world) == "repos/acme/widgets/pulls"


def test_every_origin_address_form_resolves_to_acme_widgets(tmp_path):
    # covers: BO-4500c-4-v
    # angle: criterion
    # catches: a hand parse that misses the ssh host alias (github.com-urlmonitor), the .git suffix or the ssh:// form.
    for i, origin in enumerate(ORIGINS):
        world = _emu_origin(tmp_path, origin, f"form{i}")
        ans = S.run_answer(world)
        assert (ans["status"], ans["path_used"]) == ("opened", "rest"), (origin, ans)
        assert _rest_target(world) == "repos/acme/widgets/pulls", origin


def test_local_path_origin_is_failed_repo_unresolved_naming_the_address(tmp_path):
    # covers: BO-4500c-4-v
    # angle: criterion
    # catches: a step that guesses an owner/name from a local path, or answers with another code or no address.
    for i, origin in enumerate(("/srv/git/widgets.git", "../widgets.git", "C:/repos/widgets.git")):
        world = _emu_origin(tmp_path, origin, f"local{i}")
        ans = S.run_answer(world)
        assert (ans["status"], ans["reason_code"]) == ("failed", "step_repo_unresolved"), (origin, ans)
        assert origin in ans["reason"], (origin, ans)


def test_unresolved_repository_makes_no_rest_call(tmp_path):
    # covers: BO-4500c-4-v
    # angle: criterion
    # catches: a step that calls REST against a made-up repository when origin cannot be read.
    world = _emu_origin(tmp_path, "/srv/git/widgets.git", "local")
    S.run_answer(world)
    assert T.gh_calls(world, "api") == []
    assert T.creations(world) == []


def test_one_segment_configured_repository_is_refused_account_config_invalid(tmp_path):
    # covers: BO-4500c-4-v
    # angle: criterion
    # catches: a step that accepts "widgets", "a/b/c" or "" as the repository and goes on (or says "no repository named").
    world = F.rich_world(tmp_path)
    for value in ("widgets", "a/b/c", ""):
        world.write_install_config({"github_delivery": {"repository": value}})
        ans = S.run_answer(world)
        assert (ans["status"], ans["reason_code"]) == ("refused", "policy_account_config_invalid"), (value, ans)
        assert "github_delivery.repository" in ans["reason"] and repr(value) in ans["reason"], (value, ans)


def test_malformed_repository_config_sends_nothing(tmp_path):
    # covers: BO-4500c-4-v
    # angle: criterion
    # catches: a step that pushes the branch or calls gh before it has checked the configured repository.
    world = F.rich_world(tmp_path)
    world.write_install_config({"github_delivery": {"repository": "widgets"}})
    refs = world.origin_refs()
    assert S.run_answer(world)["status"] == "refused"
    T.assert_nothing_sent_no_review(world, refs)
    assert T.gh_calls(world) == []


def test_open_pr_cli_targets_the_resolved_repository_end_to_end(tmp_path):
    # covers: BO-4500c-4-v
    # angle: reachability
    # catches: a command-line entry whose REST fallback aims at a repository other than the one origin names.
    world = _emu_origin(tmp_path, ORIGINS[0], "cli")
    result = world.run()
    ans = S.answer_of(result)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert (ans["status"], ans["path_used"]) == ("opened", "rest"), ans
    assert _rest_target(world) == "repos/acme/widgets/pulls"
    assert T.option_value(F.rest_posts(world)[0], "--hostname") == "github.com"
