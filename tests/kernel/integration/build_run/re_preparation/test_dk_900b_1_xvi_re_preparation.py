"""DK-900b-1-xvi: a run-prepared wrong version unnoticed twice is cleared and prepared again."""

# criterion: DK-900b-1-xvi
from __future__ import annotations

import copy

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run.re_preparation import _runs as rr
from tests.kernel.integration.build_run.test_redraft.test_dk_900b_1_v_three_returns import GOOD

pytestmark = pytest.mark.shared_layout_reader

SOLD_OUT, STOCKED, WEAK = rr.SOLD_OUT, rr.STOCKED, rr.WEAK
#: The preparer's first reply holds a stocked-plant alteration no draft notices.
ONCE = [{STOCKED: "gone"}, {}]
_RUNS: dict[str, rr.Seen] = {}


def _again(install, factory) -> rr.Seen:
    """Unnoticed twice; the alteration prepared again is noticed. Built once per module."""
    if "again" not in _RUNS:
        _RUNS["again"] = rr.run(install, factory.mktemp("again"), [GOOD], ONCE)
    return _RUNS["again"]


def test_unnoticed_twice_prepared_wrong_version_is_reset_before_new_tests(
        install, tmp_path_factory):
    # covers: DK-900b-1-xvi
    # angle: criterion
    seen = _again(install, tmp_path_factory)

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    assert len(seen.resets()) == 1, seen.roles()
    args = seen.resets()[0]
    assert args[:7] == ["reset", "--work-key", _answers.AC_ID, "--name", STOCKED,
                        "--trigger", "build-run"]
    # One return of the tests, then the reset and the preparer in place of a second return.
    assert seen.roles() == ["test-writer", "python-coder", "pr-reviewer", "test-breaker",
                            "test-writer", "pr-reviewer", "reset", "test-breaker"]


def test_preparer_is_asked_again_for_the_same_wrong_version(install, tmp_path_factory):
    # covers: DK-900b-1-xvi
    # angle: criterion
    seen = _again(install, tmp_path_factory)

    calls = seen.calls("test-breaker")
    assert len(calls) == 2
    asked = calls[1]["assignment"]["wrong_versions"]
    assert [item["name"] for item in asked] == [STOCKED]
    assert asked[0]["previous_alteration"] == rr.first("gone")
    assert "previous_alteration" not in str(calls[0]["assignment"])


def test_the_new_alteration_is_stored_and_checked_like_any_other(install, tmp_path_factory):
    # covers: DK-900b-1-xvi
    # angle: seam
    seen = _again(install, tmp_path_factory)

    pin = seen.pins()[STOCKED]
    old, new = _answers.WRONG[STOCKED]
    assert (pin["reset"], pin["replacements"]) == (
        False, [{"path": _answers.SOURCE_PATH, "old": old, "new": new}])
    rows = seen.project.step("wrong_version_check").output["verdict"]["results"]
    row = next(row for row in rows if row["wrong_version"] == STOCKED)
    assert (row["result"], row["source"]) == ("caught", rr.BY_RUN)
    assert seen.project.nodes().count("mark_done") == 1


def test_noticed_wrong_versions_are_not_cleared(install, tmp_path):
    # covers: DK-900b-1-xvi
    # angle: discrimination
    """The sold-out version goes unnoticed once and is then noticed; only the other is cleared."""
    seen = rr.run(install, tmp_path, [WEAK, GOOD], [{STOCKED: "gone", SOLD_OUT: "lost"}, {}])

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    assert seen.reset_names() == [STOCKED]
    asked = seen.calls("test-breaker")[1]["assignment"]["wrong_versions"]
    assert [item["name"] for item in asked] == [STOCKED]
    assert seen.pins()[SOLD_OUT]["replacements"] == rr.first("lost")


def test_declared_replacement_is_never_prepared_again(install, tmp_path):
    # covers: DK-900b-1-xvi
    # angle: discrimination
    """Control in the same run: the sold-out version, prepared by the run, is cleared once."""
    spec = copy.deepcopy(_answers.RECORD["test_spec"])
    spec[1]["declared_replacements"] = {STOCKED: rr.first("gone")}

    seen = rr.run(install, tmp_path, [WEAK], [{SOLD_OUT: "lost"}, {}],
                  changes={"test_spec": spec})

    assert seen.reset_names() == [SOLD_OUT], seen.project.record().failure
    assert (seen.outcome.status, seen.outcome.gate.gate_id) == ("waiting_human", rr.WRONG_GATE)
    assert len(seen.calls("test-breaker")) == 2
    assert len(seen.calls("test-writer")) == 4, "the declared survivor goes on as today"
    assert STOCKED in seen.question()
    assert "prepared twice" not in seen.question()


def test_failed_reset_or_second_preparation_never_counts_as_noticed(install, tmp_path):
    # covers: DK-900b-1-xvi
    # angle: failure
    seen = rr.run(install, tmp_path, [GOOD],
                  [{STOCKED: "gone"}, {STOCKED: rr.REFUSE}, {}], fail_reset=True)

    failure = seen.project.record().failure
    assert (seen.outcome.status, failure.code) == ("failed", "wrong_version_reset_failed"), failure
    assert any("reset" in warning for warning in seen.warnings), seen.warnings
    assert (seen.pins()[STOCKED]["reset"], seen.pins()[STOCKED]["replacements"]) == (
        False, rr.first("gone"))
    assert len(seen.calls("test-breaker")) == 1
    assert "mark_done" not in seen.project.nodes()

    seen.fail_reset = False
    rr.go_on(seen, [GOOD])

    failure = seen.project.record().failure
    assert (seen.outcome.status, failure.code) == (
        "failed", "wrong_version_re_preparation_failed"), failure
    assert any("prepared again" in warning for warning in seen.warnings), seen.warnings
    # The stored form stays cleared: never noticed, never back to a pin that counts.
    assert seen.pins()[STOCKED]["reset"] is True
    assert seen.pins()[STOCKED]["triggered_by"] == "build-run"
    assert "mark_done" not in seen.project.nodes()

    rr.go_on(seen, [GOOD])

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    assert seen.reset_names() == [STOCKED], "a continued run does not clear a second time"
    asked = seen.calls("test-breaker")[-1]["assignment"]["wrong_versions"]
    assert asked[0]["previous_alteration"] == rr.first("gone")
    assert len(seen.calls("test-writer")) == 2, "no further tests are asked for"
