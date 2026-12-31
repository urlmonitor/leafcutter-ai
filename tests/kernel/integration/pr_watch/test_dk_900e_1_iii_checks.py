"""DK-900e-1-iii: the run is woken when every required check of the newest commit has finished."""

from __future__ import annotations

from typing import Any

import pytest

from tests.kernel.integration.pr_watch import _support as sup

pytestmark = pytest.mark.shared_layout_reader

SIX = sup.SIX
B = "b" * 40
FIVE_GREEN = {name: "success" for name in SIX[:5]}
_UNFINISHED: dict[str, list[dict[str, Any]]] = {
    "in-progress": [{}],
    "queued": [{"checks": FIVE_GREEN,
                "runs": [{"name": "ci-6", "conclusion": None, "status": "queued"}]}],
    "status-pending": [{"checks": FIVE_GREEN, "statuses": {"ci-6": "pending"}}],
    "not-reported": [{"checks": FIVE_GREEN}],
    "unfinished-in-the-ruleset": [{"rules": SIX[:3], "protection": SIX[3:], "checks": {
        **sup.results(6), "ci-2": "pending"}}],
    "unfinished-in-classic-protection": [{"rules": SIX[:3], "protection": SIX[3:]}],
    "new-commit": [{}, {"head": B, "commits": {sup.HEAD: sup.results(6), B: sup.results(5)}}],
}


def _event(step: Any) -> tuple:
    return tuple(step.output[key] for key in
                 ("event", "checks_done", "checks_total", "merged"))


@pytest.mark.parametrize("states", _UNFINISHED.values(), ids=_UNFINISHED.keys())
def test_no_wake_up_while_a_required_check_runs_or_has_not_reported(waiting, states):
    # covers: DK-900e-1-iii
    # angle: discrimination
    waiting.show(**states[0])
    before = waiting.run_bytes()
    newest = states[-1]
    finished = {key: value for key, value in newest.items() if key in ("rules", "protection",
                                                                     "head")}

    def then(shown: dict) -> Any:
        def act() -> None:
            assert waiting.steps() == [] and waiting.run_bytes() == before
            assert waiting.record().status.value == "waiting_host"
            waiting.show(**shown)
        return act

    later = [*states[1:], *[newest] * 2]
    looks = sup.Looks(*[then(shown) for shown in later], then({**finished, "done": 6}))

    waiting.watch(looks)

    assert [_event(step) for step in waiting.steps()] == [("checks", 6, 6, False)]


@pytest.mark.parametrize("last", ["success", "failure", "cancelled", "skipped", "timed_out"])
def test_finished_checks_wake_the_run_once_green_or_red(waiting, last):
    # covers: DK-900e-1-iii
    # angle: discrimination
    def finish() -> None:
        assert waiting.steps() == [], "woken while a check runs"
        waiting.show(checks=sup.results(6, last))

    def woken_once() -> None:
        assert [_event(step) for step in waiting.steps()] == [("checks", 6, 6, False)]
        waiting.assert_asks()

    assert waiting.watch(sup.Looks(finish, None)), "it goes on although the run asks"
    woken_once()

    before = len(waiting.github.calls())
    assert waiting.watch(sup.Looks())  # the run asks, so a fresh watcher has nothing to watch
    assert len(waiting.github.calls()) == before
    woken_once()

    # A run that waits again with finished checks is told again, although watch.json notes the
    # commit: only the run's own state says whether it has the news (BO-4600i-1-vii).
    waiting.wait_again()
    assert waiting.watch_json()["reported_commit"] == sup.HEAD
    waiting.show(checks=sup.results(6, last))
    assert waiting.watch(sup.Looks()), "a run that waits with finished checks was not asked"
    woken_once()

    waiting.wait_again()
    waiting.show(head=B, checks=sup.results(6, last))
    assert waiting.watch(sup.Looks())
    woken_once()


@pytest.mark.parametrize(("source", "key"), [("rules", "integration_id"),
                                             ("protection", "app_id")])
@pytest.mark.parametrize("state", ["success", "failure"])
def test_an_app_bound_check_reported_only_as_a_status_counts_as_finished(
        waiting, source, key, state):
    # covers: DK-900e-1-iii
    # angle: boundary
    required = {source: [{"context": "ci", key: 7}], "checks": {}}
    waiting.show(**required, statuses={"ci": "pending"})

    def report() -> None:
        assert waiting.steps() == [], "woken while the status is pending"
        waiting.show(**required, statuses={"ci": state})

    waiting.watch(sup.Looks(report, None))

    assert [_event(step) for step in waiting.steps()] == [("checks", 1, 1, False)]


def test_an_old_queued_suite_beside_a_newer_finished_one_does_not_hold_the_run(waiting):
    # covers: DK-900e-1-iii
    # angle: boundary
    def suites(old: str | None, new: str | None, open_status: str) -> dict:
        return {"rules": ["ci"], "checks": {}, "runs": [
            {"id": number, "suite": number, "name": "ci", "conclusion": result,
             "status": open_status} for number, result in ((1, old), (2, new))]}

    waiting.show(**suites("success", None, "in_progress"))

    def stuck_old_suite() -> None:
        assert waiting.steps() == [], "woken while the newest suite still runs"
        waiting.show(**suites(None, "success", "queued"))

    waiting.watch(sup.Looks(stuck_old_suite, None))

    assert [_event(step) for step in waiting.steps()] == [("checks", 1, 1, False)]


@pytest.mark.parametrize("repository", ["none-configured", "plan-has-no-rules"])
def test_a_repository_without_required_checks_wakes_the_run_at_the_first_look(
        waiting, repository):
    # covers: DK-900e-1-iii
    # angle: criterion
    upgrade = {"rules/branches": "upgrade", "repos/shop/plants/branches/main": "upgrade"}
    waiting.show(rules=(), faults=upgrade if repository == "plan-has-no-rules" else None)

    def woken() -> None:
        assert [_event(step) for step in waiting.steps()] == [("checks", 0, 0, False)]

    waiting.watch(sup.Looks(woken))

    woken()
