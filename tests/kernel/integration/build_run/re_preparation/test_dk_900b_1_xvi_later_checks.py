"""DK-900b-1-xvi: after the wrong version was prepared again: the limit of one and the question."""

# criterion: DK-900b-1-xvi
from __future__ import annotations

import pytest

from tests.kernel.integration.build_run.re_preparation import _runs as rr
from tests.kernel.integration.build_run.test_redraft.test_dk_900b_1_v_three_returns import GOOD

pytestmark = pytest.mark.shared_layout_reader

SOLD_OUT, STOCKED, WEAK = rr.SOLD_OUT, rr.STOCKED, rr.WEAK
#: The stocked-plant version is never noticed; the sold-out one from the second draft on.
REPLIES = [{STOCKED: "gone", SOLD_OUT: "lost"},
           {STOCKED: "vanished", SOLD_OUT: "lost"},
           {STOCKED: "vanished", SOLD_OUT: "missing"}]
_RUNS: dict[str, rr.Seen] = {}


def _long(install, factory) -> rr.Seen:
    """Four checks and the question; built once per module, and read before any answer."""
    if "long" not in _RUNS:
        seen = rr.run(install, factory.mktemp("long"), [GOOD, WEAK], REPLIES)
        assert seen.outcome.status == "waiting_human", seen.project.record().failure
        seen.extra = {"roles": seen.roles(), "names": seen.reset_names(),
                      "question": seen.question(), "gate": seen.outcome.gate.gate_id,
                      "asked": [[item["name"] for item in call["assignment"]["wrong_versions"]]
                                for call in seen.calls("test-breaker")]}
        _RUNS["long"] = seen
    return _RUNS["long"]


def test_second_survival_goes_on_as_today(install, tmp_path_factory):
    # covers: DK-900b-1-xvi
    # angle: boundary
    seen = _long(install, tmp_path_factory).extra
    roles = seen["roles"]
    writers = [at for at, role in enumerate(roles) if role == "test-writer"]
    resets = [at for at, role in enumerate(roles) if role == "reset"]

    assert seen["gate"] == rr.WRONG_GATE
    assert len(writers) == 4, "the new alteration survives and the tests still go back"
    # Cleared and prepared at the second check, before the third request for tests.
    assert writers[1] < resets[0] < writers[2], roles
    assert roles[resets[0] + 1] == "test-breaker"


def test_at_most_once_per_wrong_version_across_checks_and_resume(install, tmp_path_factory):
    # covers: DK-900b-1-xvi
    # angle: discrimination
    seen = _long(install, tmp_path_factory)

    # STOCKED goes unnoticed four times, SOLD_OUT from the second check on: one reset each.
    assert seen.extra["names"] == [STOCKED, SOLD_OUT]
    # Never at a first unnoticed check: after the second draft of the tests, then after the third.
    roles = seen.extra["roles"]
    assert [roles[:at].count("test-writer") for at, role in enumerate(roles)
            if role == "reset"] == [2, 3], roles
    assert seen.extra["asked"] == [[SOLD_OUT, STOCKED], [STOCKED], [SOLD_OUT]]

    rr.answer(seen, "retry", [WEAK])
    rr.answer(seen, "redraft", [WEAK])

    assert (seen.outcome.status, seen.outcome.gate.gate_id) == ("waiting_human", rr.WRONG_GATE)
    assert seen.reset_names() == [STOCKED, SOLD_OUT]
    assert len(seen.calls("test-breaker")) == 3
    assert "prepared twice" in seen.question()


def test_question_says_prepared_twice(install, tmp_path_factory):
    # covers: DK-900b-1-xvi
    # angle: criterion
    question = _long(install, tmp_path_factory).extra["question"]

    for name in (STOCKED, SOLD_OUT):
        assert f"'{name}' was prepared twice" in question


def test_question_shows_both_alterations_in_full(install, tmp_path_factory):
    # covers: DK-900b-1-xvi
    # angle: criterion
    question = _long(install, tmp_path_factory).extra["question"]

    # STOCKED: gone, then vanished; SOLD_OUT: lost, then missing.
    for word in ("gone", "vanished", "lost", "missing"):
        assert rr.altered(word) in question, word
