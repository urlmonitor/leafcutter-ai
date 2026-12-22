"""
MODULE: unit_tests/scripts/open_pr/test_bo4500c_2_iii_auth_status.py
GOAL: BO-4500c-2-iii - a named account that is not logged in, or an active-account report the step
    cannot read, stops the call before anything leaves the workspace; the report is read for the
    repository's own host, never the first active marker.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _bo4500c_support as S  # noqa: E402


def _world(tmp_path: Path, name: str = "w", **kwargs) -> S.World:
    root = tmp_path / name
    root.mkdir()
    world = S.World(root, **kwargs)
    world.name_account()
    return world


def _not_logged_in(world: S.World) -> None:
    world.set_state(hosts={"github.com": {"logged_in": [S.OTHER], "active": S.OTHER}})


def test_account_without_a_stored_login_is_refused_not_logged_in(tmp_path):
    # covers: BO-4500c-2-iii
    # angle: criterion
    world = _world(tmp_path)
    _not_logged_in(world)
    ans = S.run_answer(world)
    assert ans["status"] == "refused" and ans["reason_code"] == "policy_account_not_logged_in", ans
    assert S.ACCOUNT in ans["reason"] and "gh" in ans["reason"] and "log" in ans["reason"].lower(), ans["reason"]
    assert "login" not in world.kinds(), "the step never runs a login itself"


def test_not_logged_in_sends_nothing_and_opens_no_review(tmp_path):
    # covers: BO-4500c-2-iii
    # angle: criterion
    world = _world(tmp_path)
    _not_logged_in(world)
    refs = world.origin_refs()
    ans = S.run_answer(world)
    assert ans["reason_code"] == "policy_account_not_logged_in", ans
    S.assert_nothing_left(world, refs)
    assert world.state()["created"] == []


def test_unreadable_auth_status_report_is_failed_auth_status_unreadable_with_gh_output(tmp_path):
    # covers: BO-4500c-2-iii
    # angle: criterion
    nonzero = _world(tmp_path, "nonzero")
    nonzero.set_state(status_exit=3)
    a = S.run_answer(nonzero)
    assert a["status"] == "failed" and a["reason_code"] == "step_auth_status_unreadable", a
    assert "fake gh: auth status failed" in a["detail"], a["detail"]
    noactive = _world(tmp_path, "noactive")
    noactive.set_state(status_no_active=True)
    b = S.run_answer(noactive)
    assert b["status"] == "failed" and b["reason_code"] == "step_auth_status_unreadable", b
    assert "Logged in to github.com" in b["detail"], b["detail"]


def test_unreadable_report_does_not_assume_the_configured_account_is_active(tmp_path):
    # covers: BO-4500c-2-iii
    # angle: criterion
    for name, knob in (("nonzero", {"status_exit": 1}), ("noactive", {"status_no_active": True})):
        world = _world(tmp_path, name)
        world.set_state(**knob)
        refs = world.origin_refs()
        ans = S.run_answer(world)
        assert ans["reason_code"] == "step_auth_status_unreadable", (name, ans)
        assert ans["account"] is None, (name, ans)
        S.assert_nothing_left(world, refs)


def _multi_host(world: S.World) -> None:
    world.set_state(hosts={
        "ghe.example.com": {"logged_in": [S.ACCOUNT], "active": S.ACCOUNT},
        "github.com": {"logged_in": [S.OTHER, S.ACCOUNT], "active": S.OTHER},
    }, switch_noop=True)


def test_multi_host_report_reads_the_repository_host_not_the_first_active_marker(tmp_path):
    # covers: BO-4500c-2-iii
    # angle: discrimination
    plain = _world(tmp_path, "plain")
    _multi_host(plain)
    ans = S.run_answer(plain)
    assert ans["status"] == "refused" and ans["reason_code"] == "policy_account_mismatch", ans
    assert S.ACCOUNT in ans["reason"] and S.OTHER in ans["reason"], ans["reason"]
    alias = _world(tmp_path, "alias", origin_url="git@github.com-urlmonitor:octo/demo.git",
                   ssh_hosts={"github.com-urlmonitor": "github.com"})
    _multi_host(alias)
    again = S.run_answer(alias)
    assert again["reason_code"] == "policy_account_mismatch", again
    assert S.OTHER in again["reason"], again["reason"]
    control = _world(tmp_path, "control")
    control.set_state(hosts={
        "ghe.example.com": {"logged_in": [S.OTHER], "active": S.OTHER},
        "github.com": {"logged_in": [S.OTHER, S.ACCOUNT], "active": S.OTHER},
    })
    assert S.run_answer(control)["status"] == "opened", "github.com's own active account is the one that counts"


def test_unscoped_report_is_still_read_for_the_repository_host(tmp_path):
    # covers: BO-4500c-2-iii
    # angle: discrimination
    # A gh that prints every host despite --hostname: another host's active account listed
    # first must not be taken for the repository host's active account.
    world = _world(tmp_path, "unscoped")
    world.set_state(hosts={
        "ghe.example.com": {"logged_in": [S.ACCOUNT], "active": S.ACCOUNT},
        "github.com": {"logged_in": [S.OTHER, S.ACCOUNT], "active": S.OTHER},
    }, switch_noop=True, status_all_hosts=True)
    refs = world.origin_refs()
    ans = S.run_answer(world)
    assert ans["status"] == "refused" and ans["reason_code"] == "policy_account_mismatch", ans
    assert S.OTHER in ans["reason"], ans["reason"]
    S.assert_nothing_left(world, refs)


def test_open_pr_cli_refuses_a_missing_login_end_to_end(tmp_path):
    # covers: BO-4500c-2-iii
    # angle: reachability
    world = _world(tmp_path)
    _not_logged_in(world)
    done = world.run()
    ans = S.answer_of(done)
    assert ans["status"] == "refused" and ans["reason_code"] == "policy_account_not_logged_in", ans
    assert done.returncode == 1
    assert "switch" in world.kinds() and "push" not in world.kinds()
