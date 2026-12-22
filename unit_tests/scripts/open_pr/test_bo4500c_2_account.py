"""
MODULE: unit_tests/scripts/open_pr/test_bo4500c_2_account.py
GOAL: BO-4500c-2 - the shared review step works under the account the install configuration names
    (or makes no switch when it names none) and proves a switch took. The REAL step runs as a
    subprocess; a stateful fake gh records every call in order (see _bo4500c_support).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_support as S  # noqa: E402


def _world(tmp_path: Path, name: str = "w", *, account: str | None = S.ACCOUNT) -> S.World:
    root = tmp_path / name
    root.mkdir()
    world = S.World(root)
    if account is not None:
        world.name_account(account)
    return world


def _switch_users(world: S.World) -> list[str]:
    users = []
    for call in world.calls():
        if call["kind"] == "switch":
            argv = call["argv"]
            for flag in ("--user", "-u"):
                if flag in argv:
                    users.append(argv[argv.index(flag) + 1])
    return users


def test_switch_precedes_every_gh_call_that_reads_or_creates_a_review(tmp_path):
    # covers: BO-4500c-2
    # angle: criterion
    world = _world(tmp_path)
    ans = S.run_answer(world)
    assert ans["status"] == "opened", ans
    kinds = world.kinds()
    assert "switch" in kinds, kinds
    first_review = min(kinds.index(k) for k in S.REVIEW_CALLS if k in kinds)
    assert kinds.index("switch") < first_review, kinds
    assert _switch_users(world) == [S.ACCOUNT]


def test_active_account_is_read_from_gh_after_the_switch(tmp_path):
    # covers: BO-4500c-2
    # angle: criterion
    world = _world(tmp_path)
    world.set_state(switch_noop=True)  # exit 0 yet nothing changes: the exit code alone must not be trusted
    ans = S.run_answer(world)
    kinds = world.kinds()
    assert "switch" in kinds and "status" in kinds, kinds
    assert kinds.index("status") > kinds.index("switch"), kinds
    assert ans["status"] == "refused", ans


def test_answer_names_the_verified_account(tmp_path):
    # covers: BO-4500c-2
    # angle: criterion
    ok = S.run_answer(_world(tmp_path, "ok"))
    assert ok["status"] == "opened" and ok["account"] == S.ACCOUNT
    lying = _world(tmp_path, "lying")
    lying.set_state(switch_noop=True)
    bad = S.run_answer(lying)
    assert bad["account"] != S.ACCOUNT, "the answer must not echo the configured account when gh reports another"


def test_step_does_not_switch_back_after_the_call(tmp_path):
    # covers: BO-4500c-2
    # angle: criterion
    opened = _world(tmp_path, "opened")
    assert S.run_answer(opened)["status"] == "opened"
    assert opened.state()["hosts"]["github.com"]["active"] == S.ACCOUNT
    assert _switch_users(opened) == [S.ACCOUNT]
    later = _world(tmp_path, "later")
    later.checkout("main")  # refused after the account is settled (default branch)
    assert S.run_answer(later)["status"] == "refused"
    assert later.state()["hosts"]["github.com"]["active"] == S.ACCOUNT
    assert _switch_users(later) == [S.ACCOUNT]


def test_no_account_named_means_no_switch_call(tmp_path):
    # covers: BO-4500c-2
    # angle: criterion
    world = _world(tmp_path, account=None)
    ans = S.run_answer(world)
    assert ans["status"] == "opened", ans
    assert "switch" not in world.kinds()
    nokey = _world(tmp_path, "nokey", account=None)
    nokey.write_install_config({"github_delivery": {}})
    assert S.run_answer(nokey)["status"] == "opened"
    assert "switch" not in nokey.kinds()


def test_no_account_named_answer_reports_the_active_account_from_gh(tmp_path):
    # covers: BO-4500c-2
    # angle: criterion
    world = _world(tmp_path, account=None)
    ans = S.run_answer(world)
    assert ans["account"] == S.OTHER, ans
    assert "status" in world.kinds()


def test_switch_that_did_not_take_is_refused_account_mismatch_naming_both(tmp_path):
    # covers: BO-4500c-2
    # angle: discrimination
    world = _world(tmp_path)
    world.set_state(switch_noop=True)
    ans = S.run_answer(world)
    assert ans["status"] == "refused" and ans["reason_code"] == "policy_account_mismatch", ans
    assert S.ACCOUNT in ans["reason"] and S.OTHER in ans["reason"], ans["reason"]
    control = _world(tmp_path, "control")
    assert S.run_answer(control)["status"] == "opened"


def test_account_mismatch_sends_nothing_and_opens_no_review(tmp_path):
    # covers: BO-4500c-2
    # angle: discrimination
    world = _world(tmp_path)
    world.set_state(switch_noop=True)
    refs = world.origin_refs()
    ans = S.run_answer(world)
    assert ans["reason_code"] == "policy_account_mismatch", ans
    S.assert_nothing_left(world, refs)
    assert world.state()["created"] == []


def test_account_comes_only_from_the_install_configuration(tmp_path):
    # covers: BO-4500c-2
    # angle: criterion
    seen = []
    for index, login in enumerate(("octo-alpha", "octo-beta")):
        root = tmp_path / f"w{index}"
        root.mkdir()
        world = S.World(root)
        world.set_state(hosts={"github.com": {"logged_in": [S.OTHER, login], "active": S.OTHER}})
        world.name_account(login)
        assert S.run_answer(world)["status"] == "opened"
        assert _switch_users(world) == [login]
        everything = " ".join(" ".join(c["argv"]) for c in world.calls() if c["tool"] == "gh")
        assert S.ACCOUNT not in everything
        seen.append(login)
    assert seen == ["octo-alpha", "octo-beta"]
    assert S.STEP_SCRIPT.exists(), "templates/scripts/open_pr.py must exist"
    files = sorted(S.STEP_SCRIPT.parent.glob("open_pr*.py")) + sorted(S.STEP_CONFIG.parent.glob("open_pr_step*.json"))
    assert S.STEP_SCRIPT in files and S.STEP_CONFIG in files
    for path in files:
        text = path.read_text()
        for literal in (S.ACCOUNT, S.OTHER, "octo-alpha", "octo-beta", "urlmonitor", "henzeh"):
            assert literal not in text, f"{path.name} hard-codes the account literal {literal!r}"


def test_open_pr_cli_switches_to_the_configured_account_end_to_end(tmp_path):
    # covers: BO-4500c-2
    # angle: reachability
    world = _world(tmp_path)
    done = world.run()
    ans = S.answer_of(done)
    assert done.returncode == 0
    assert ans["status"] == "opened" and ans["account"] == S.ACCOUNT, ans
    assert "switch" in world.kinds()
    # the verified account is consumed: the created review belongs to it
    assert world.state()["created"][-1]["author"] == S.ACCOUNT
