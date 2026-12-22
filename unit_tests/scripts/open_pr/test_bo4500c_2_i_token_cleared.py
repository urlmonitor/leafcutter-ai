"""
MODULE: unit_tests/scripts/open_pr/test_bo4500c_2_i_token_cleared.py
GOAL: BO-4500c-2-i - an environment token can never override the account: the variables named in
    config/open_pr_step.json cleared_environment_variables are removed from the environment of
    EVERY child the step starts (gh and git), and never from the caller's own environment.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_support as S  # noqa: E402

TOKENS = {"GH_TOKEN": f"token-of-{S.OTHER}", "GITHUB_TOKEN": f"token-of-{S.OTHER}"}


def _world(tmp_path: Path, name: str = "w") -> S.World:
    root = tmp_path / name
    root.mkdir()
    world = S.World(root)
    world.name_account()
    return world


def _dirty(world: S.World) -> list[tuple[str, list[str], list[str]]]:
    return [(c["kind"] if c["kind"] != "other" else c["tool"], c["argv"][:3], sorted(c["tokens"]))
            for c in world.calls() if c["tokens"]]


def test_review_is_created_under_the_stored_account_not_the_token_account(tmp_path):
    # covers: BO-4500c-2-i
    # angle: discrimination
    world = _world(tmp_path)
    ans = S.answer_of(world.run(env=world.env(tokens=TOKENS)))
    assert ans["status"] == "opened", ans
    created = world.state()["created"]
    assert [pr["author"] for pr in created] == [S.ACCOUNT], created
    only_gh = _world(tmp_path, "gh_only")
    S.answer_of(only_gh.run(env=only_gh.env(tokens={"GITHUB_TOKEN": TOKENS["GITHUB_TOKEN"]})))
    assert [pr["author"] for pr in only_gh.state()["created"]] == [S.ACCOUNT]


def test_caller_environment_is_unchanged_after_the_call(tmp_path, monkeypatch, capsys):
    # covers: BO-4500c-2-i
    # angle: criterion
    import os

    world = _world(tmp_path)
    step = S.load_step_module()
    for key, value in world.env(tokens=TOKENS).items():
        monkeypatch.setenv(key, value)
    monkeypatch.chdir(world.workspace)
    step.main(world.argv()[2:])
    out = capsys.readouterr().out
    assert json.loads(out)["status"] == "opened", out
    assert os.environ["GH_TOKEN"] == TOKENS["GH_TOKEN"]
    assert os.environ["GITHUB_TOKEN"] == TOKENS["GITHUB_TOKEN"]
    assert [pr["author"] for pr in world.state()["created"]] == [S.ACCOUNT]


def _four_paths(tmp_path: Path) -> dict[str, S.World]:
    worlds = {}
    for path in ("cli", "rest", "reuse", "mismatch"):
        world = _world(tmp_path, path)
        if path == "rest":
            world.set_state(emu_block=True)
        elif path == "reuse":
            world.set_state(existing_prs=[{"number": 42, "url": "https://github.com/octo/demo/pull/42",
                                           "headRefName": S.BRANCH, "baseRefName": "main", "state": "OPEN"}])
        elif path == "mismatch":
            world.set_state(switch_noop=True)
        worlds[path] = world
    return worlds


def test_no_recorded_call_on_any_of_four_paths_carries_a_token(tmp_path):
    # covers: BO-4500c-2-i
    # angle: discrimination
    expected = {"cli": ("opened", "cli"), "rest": ("opened", "rest"), "reuse": ("reused", None),
                "mismatch": ("refused", None)}
    for path, world in _four_paths(tmp_path).items():
        ans = S.answer_of(world.run(env=world.env(tokens={**TOKENS, "GH_ENTERPRISE_TOKEN": "x"})))
        assert (ans["status"], ans["path_used"]) == expected[path], (path, ans)
        assert len(world.calls()) >= 2, path
        leaked = [c for c in _dirty(world) if "GH_TOKEN" in c[2] or "GITHUB_TOKEN" in c[2]]
        assert leaked == [], (path, leaked)
    # the cleared set is data: a contract copy that adds GH_ENTERPRISE_TOKEN clears it with no code change
    contract = json.loads(S.STEP_CONFIG.read_text())
    assert {"GH_TOKEN", "GITHUB_TOKEN"} <= set(contract["cleared_environment_variables"])
    wide = _world(tmp_path, "wide")
    script = S.copy_step_layout(tmp_path / "wide_layout", {
        "cleared_environment_variables": [*contract["cleared_environment_variables"], "GH_ENTERPRISE_TOKEN"]})
    S.answer_of(wide.run(script=script, env=wide.env(tokens={"GH_ENTERPRISE_TOKEN": "x"})))
    assert wide.calls() and _dirty(wide) == []
    narrow = _world(tmp_path, "narrow")
    script = S.copy_step_layout(tmp_path / "narrow_layout", {"cleared_environment_variables": ["GH_TOKEN"]})
    S.answer_of(narrow.run(script=script, env=narrow.env(tokens={"GITHUB_TOKEN": "x"})))
    assert any("GITHUB_TOKEN" in c["tokens"] for c in narrow.calls()), \
        "the cleared names must come from the contract file, not from code"


def test_every_call_site_is_cleared_including_switch_check_default_branch_lookup_create_rest_and_readback(tmp_path):
    # covers: BO-4500c-2-i
    # angle: discrimination
    world = _world(tmp_path)
    world.set_state(emu_block=True)
    ans = S.answer_of(world.run(env=world.env(tokens=TOKENS)))
    assert ans["status"] == "opened" and ans["path_used"] == "rest", ans
    calls = world.calls()
    by_kind: dict[str, list[dict]] = {}
    for call in calls:
        by_kind.setdefault(call["kind"], []).append(call)
    for site in ("switch", "status", "list", "create", "api", "push"):
        assert site in by_kind, f"call site {site!r} never ran: {sorted(by_kind)}"
        for call in by_kind[site]:
            assert call["tokens"] == {}, f"{site} call {call['argv']} carried {sorted(call['tokens'])}"
    default_read = by_kind.get("repo_view", []) + [c for c in by_kind["api"] if "POST" not in c["argv"]]
    assert default_read, "the default-branch read must be a gh call"
    readback = by_kind["list"] + [c for c in by_kind["api"] if "POST" not in c["argv"]]
    assert len(readback) >= 2, "a look-up before creation and a read-back after it are both required"
    assert all(c["tokens"] == {} for c in calls), _dirty(world)


def test_open_pr_cli_with_tokens_in_its_environment_is_reachable(tmp_path):
    # covers: BO-4500c-2-i
    # angle: reachability
    world = _world(tmp_path)
    done = world.run(env=world.env(tokens=TOKENS))
    ans = S.answer_of(done)
    assert done.returncode == 0 and ans["status"] == "opened", ans
    assert world.calls() and _dirty(world) == []
    assert world.state()["created"][-1]["author"] == S.ACCOUNT
