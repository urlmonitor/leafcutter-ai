"""DK-900b-1-i: the one reading of a pull request, against the shared stand-in for GitHub.

No network and no credentials. The watcher (DK-900e-1-iii) and the merge question
(BO-4600i-1-vii) build on this reading.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

from kernel.graphs.pr_watch import pull_request as reading
from kernel.graphs.pr_watch import settings
from tests.kernel.integration.run_feedback import _gh_stand_in as gh

HEAD = "a" * 40
PACKAGE = Path(__file__).resolve().parents[4]


@pytest.fixture
def github(monkeypatch, tmp_path) -> gh.GitHub:
    return gh.install(monkeypatch, tmp_path)


def _required(timeout_seconds: float = reading.CALL_TIMEOUT_SECONDS) -> dict:
    made = reading.Reader(timeout_seconds=timeout_seconds)
    ref = reading.ref_of(gh.URL)
    return made.required_results(ref, made.pull_request(ref))


@pytest.mark.parametrize(("state", "expected"), [
    ("OPEN", "open"), ("MERGED", "merged"), ("CLOSED", "closed")])
def test_state_and_newest_commit_come_from_github(github, state, expected):
    # covers: DK-900b-1-i
    # angle: criterion
    github.show(pr_state=state, head=HEAD)

    found = reading.Reader().pull_request(reading.ref_of(gh.URL))

    assert (found.number, found.state, found.head_sha, found.base_branch) == (
        301, expected, HEAD, "main")


def test_required_names_come_from_rulesets_and_classic_protection(github):
    # covers: DK-900b-1-i
    # angle: discrimination
    github.show(rules=("lint",), protection=("unit", "lint"), statuses={"unit": "failure"},
                checks={"lint": "success", "optional": "pending"})

    assert _required() == {"lint": "success", "unit": "failure"}
    assert not [call for call in github.calls() if call[-1].endswith("/protection")]


def test_a_required_check_that_has_not_reported_or_still_runs_has_no_result(github):
    # covers: DK-900b-1-i
    # angle: boundary
    github.show(rules=("lint", "unit", "late"), statuses={"unit": "pending"},
                checks={"lint": "pending"})

    assert _required() == {"lint": None, "unit": None, "late": None}


def test_the_upgrade_answer_alone_means_no_required_checks(github):
    # covers: DK-900b-1-i
    # angle: boundary
    github.show(rules=("lint",), faults={"rules/branches": "upgrade"})

    assert _required() == {}


@pytest.mark.parametrize(("address", "fault"), [
    ("rules/branches", "missing"), ("repos/shop/plants/branches/main", "missing"),
    ("rules/branches", "garbled"), ("pulls/301", "garbled"), ("check-runs", "missing"),
    ("check-runs", "upgrade")])
def test_an_address_that_cannot_be_read_is_never_no_checks(github, address, fault):
    # covers: DK-900b-1-i
    # angle: failure
    github.show(rules=("lint",), faults={address: fault})

    with pytest.raises(reading.PullRequestUnreadable):
        _required()


def test_a_call_that_hangs_ends_at_its_time_limit(github):
    # covers: DK-900b-1-i
    # angle: failure
    github.show(faults={"pulls/301": "hang"})

    with pytest.raises(reading.PullRequestUnreadable, match="within 5 seconds"):
        _required(timeout_seconds=5)


def test_the_named_account_is_used_without_switching_and_its_token_stays_hidden(
        github, caplog):
    # covers: DK-900b-1-i
    # angle: discrimination
    caplog.set_level(logging.DEBUG)
    github.show(pr_state="MERGED")

    found = reading.Reader(account="octo-maintainer").pull_request(reading.ref_of(gh.URL))

    assert found.state == "merged"
    assert github.calls()[0] == [
        "auth", "token", "--hostname", "github.com", "--user", "octo-maintainer"]
    assert github.tokens() == [None, "stand-in-token"]
    assert not [call for call in github.calls() if call[:2] == ["auth", "switch"]]
    assert "stand-in-token" not in caplog.text


def test_an_account_that_cannot_be_used_is_unreadable_and_reads_nothing(github):
    # covers: DK-900b-1-i
    # angle: failure
    github.show(faults={"auth token": "missing"})

    with pytest.raises(reading.PullRequestUnreadable, match="octo-maintainer"):
        reading.Reader(account="octo-maintainer").pull_request(reading.ref_of(gh.URL))

    assert len(github.calls()) == 1


def test_an_address_that_is_no_pull_request_is_unreadable():
    # covers: DK-900b-1-i
    # angle: boundary
    with pytest.raises(reading.PullRequestUnreadable):
        reading.ref_of(None)


def _install(project: Path, delivery: object) -> Path:
    root = project / ".leafcutter"
    for source, target in (("templates/scripts/open_pr_config.py", "scripts"),
                           ("config/open_pr_step.json", "config")):
        (root / target).mkdir(parents=True, exist_ok=True)
        (root / target / Path(source).name).write_bytes((PACKAGE / source).read_bytes())
    (project / ".claude").mkdir()
    (project / ".claude" / "skills_config.json").write_text(
        json.dumps({"github_delivery": delivery}), encoding="utf-8")
    return root


def test_the_account_is_the_one_github_delivery_names(tmp_path):
    # covers: DK-900b-1-i
    # angle: criterion
    root = _install(tmp_path, {"account": "octo-maintainer"})

    assert settings.delivery_account(root) == "octo-maintainer"


def test_an_unusable_account_setting_is_unreadable_not_no_account(tmp_path):
    # covers: DK-900b-1-i
    # angle: failure
    root = _install(tmp_path, {"account": 42})

    with pytest.raises(reading.PullRequestUnreadable, match="account"):
        settings.delivery_account(root)
