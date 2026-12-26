"""DK-900b-1-i: cases in which a careless reading would say more than GitHub does.

Red never reads as green, a wrong answer never as "nothing required", and no token or code of a
workspace gets a way in. No network and no credentials: the shared stand-in for GitHub.
"""

from __future__ import annotations

import logging
import time

import pytest

from kernel.graphs.pr_watch import pull_request as reading
from kernel.graphs.pr_watch import settings
from tests.kernel.integration.pr_watch.test_dk_900b_1_i_pr_reading import _install
from tests.kernel.integration.run_feedback import _gh_stand_in as gh

RED, GREEN = "failure", "success"
ENTERPRISE = ("GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN")


@pytest.fixture
def github(monkeypatch, tmp_path) -> gh.GitHub:
    return gh.install(monkeypatch, tmp_path)


def _required() -> dict:
    made = reading.Reader()
    ref = reading.ref_of(gh.URL)
    return made.required_results(ref, made.pull_request(ref))


def _run(conclusion: str | None, **more: int) -> dict:
    return {"name": "ci", "conclusion": conclusion, **more}


@pytest.mark.parametrize(("runs", "statuses", "expected"), [
    ([_run(RED, app=1, id=1), _run(GREEN, app=2, id=2)], {}, RED),
    ([_run(GREEN, app=2, id=2), _run(RED, app=1, id=1)], {}, RED),
    ([_run(RED)], {"ci": GREEN}, RED),
    ([_run(GREEN)], {"ci": RED}, RED),
    ([_run(RED, app=1), _run(None, app=2)], {}, None),
    ([_run(GREEN, suite=1, id=1), _run(RED, suite=2, id=2)], {}, RED),
    ([_run(RED, id=1), _run(GREEN, id=2)], {}, GREEN),
    ([_run(GREEN, id=2), _run(RED, id=1)], {}, GREEN),
    ([_run(GREEN, id=1), _run(RED, id=2)], {}, RED),
], ids=["apps-red-green", "apps-green-red", "run-red-status-green", "run-green-status-red",
        "one-still-running", "other-suite", "rerun-green", "rerun-listed-first", "rerun-red"])
def test_the_worst_result_of_one_name_wins_and_a_rerun_replaces_its_run(
        github, runs, statuses, expected):
    # covers: DK-900b-1-i
    # angle: discrimination
    github.show(rules=("ci",), runs=runs, statuses=statuses)

    assert _required() == {"ci": expected}


@pytest.mark.parametrize(("source", "key"), [("rules", "integration_id"),
                                             ("protection", "app_id")])
def test_a_check_of_another_app_does_not_satisfy_a_rule_that_names_one(github, source, key):
    # covers: DK-900b-1-i
    # angle: discrimination
    required = {source: [{"context": "ci", key: 7}]}

    github.show(**required, runs=[_run(GREEN, app=999)], statuses={"ci": GREEN})
    assert _required() == {"ci": None}

    github.show(**required, runs=[_run(GREEN, app=7), _run(RED, app=999)])
    assert _required() == {"ci": GREEN}

    github.show(**required, runs=[_run(GREEN, app=7)], statuses={"ci": RED})
    assert _required() == {"ci": RED}


def test_a_classic_check_without_an_app_is_satisfied_by_any(github):
    # covers: DK-900b-1-i
    # angle: boundary
    github.show(protection=[{"context": "ci", "app_id": None}], runs=[_run(GREEN, app=999)])

    assert _required() == {"ci": GREEN}


@pytest.mark.parametrize(("address", "fault"), [
    ("rules/branches", "null"), ("rules/branches", "empty"),
    ("repos/shop/plants/branches/main", "null"), ("repos/shop/plants/branches/main", "empty"),
    ("check-runs", "null"), ("/status?", "null")])
def test_a_successful_answer_of_the_wrong_shape_is_unreadable(github, address, fault):
    # covers: DK-900b-1-i
    # angle: failure
    github.show(rules=("lint",), faults={address: fault})

    with pytest.raises(reading.PullRequestUnreadable):
        _required()


def test_every_page_of_rules_and_check_runs_is_read(github):
    # covers: DK-900b-1-i
    # angle: boundary
    names = [f"ci-{number}" for number in range(130)]
    github.show(rules=names, checks=dict.fromkeys(names, GREEN))

    assert _required() == dict.fromkeys(names, GREEN)


def test_only_the_github_com_token_variables_are_removed(github, monkeypatch):
    # covers: DK-900b-1-i
    # angle: discrimination
    for name in (*ENTERPRISE, "GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.setenv(name, f"inherited-{name}")

    reading.Reader().pull_request(reading.ref_of(gh.URL))

    assert github.environments() == [{
        "GH_TOKEN": None, "GITHUB_TOKEN": None,
        **{name: f"inherited-{name}" for name in ENTERPRISE}}]


@pytest.mark.parametrize("account", [None, "octo-maintainer"])
def test_a_token_echoed_by_gh_reaches_neither_the_message_nor_the_log(
        github, monkeypatch, caplog, account):
    # covers: DK-900b-1-i
    # angle: failure
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("GH_ENTERPRISE_TOKEN", "inherited-enterprise-secret")
    github.show(faults={"pulls/301": "leak"})

    with pytest.raises(reading.PullRequestUnreadable, match="bad credentials") as found:
        reading.Reader(account=account).pull_request(reading.ref_of(gh.URL))

    for secret in ("stand-in-token", "inherited-enterprise-secret"):
        assert secret not in str(found.value) + caplog.text


def test_the_time_limit_holds_when_a_grandchild_keeps_the_pipes(github):
    # covers: DK-900b-1-i
    # angle: failure
    github.show(faults={"pulls/301": "orphan"})
    began = time.monotonic()

    with pytest.raises(reading.PullRequestUnreadable, match="within 10 seconds"):
        reading.Reader(timeout_seconds=10).pull_request(reading.ref_of(gh.URL))

    assert time.monotonic() - began < 20
    time.sleep(max(0.0, began + 40 - time.monotonic()))
    assert not github.state.with_suffix(".survivor").exists(), "the grandchild was not killed"


def test_the_account_is_read_without_running_code_of_the_current_directory(
        tmp_path, monkeypatch):
    # covers: DK-900b-1-i
    # angle: failure
    root = _install(tmp_path, {"account": "octo-maintainer"})
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "json.py").write_text(
        "open('EXECUTED', 'w').close()\nraise ImportError('workspace json.py ran')\n",
        encoding="utf-8")
    monkeypatch.chdir(workspace)

    assert settings.delivery_account(root) == "octo-maintainer"
    assert not (workspace / "EXECUTED").exists()
