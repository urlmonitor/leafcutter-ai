"""DK-900b-1-xvi: only the same stored wrong version counts, and only one this run prepared."""

# criterion: DK-900b-1-xvi
from __future__ import annotations

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run.re_preparation import _runs as rr
from tests.kernel.integration.build_run.test_redraft.test_dk_900b_1_v_three_returns import (
    CODE,
    GOOD,
)

pytestmark = pytest.mark.shared_layout_reader

SOLD_OUT, STOCKED, WEAK = rr.SOLD_OUT, rr.STOCKED, rr.WEAK
TAG = f"# {_answers.AC_ID}\n"


def _at(old: str, new: str) -> list[dict[str, str]]:
    return [{"path": _answers.SOURCE_PATH, "old": old, "new": new}]


def _writers_before_each_reset(seen: rr.Seen) -> list[int]:
    roles = seen.roles()
    return [roles[:at].count("test-writer") for at, role in enumerate(roles) if role == "reset"]


def test_an_alteration_replaced_on_the_way_does_not_count_for_the_next_one(install, tmp_path):
    # covers: DK-900b-1-xvi
    # angle: discrimination
    """The first alteration goes unnoticed once; the coder then redrafts the code, so the
    preparer plants another on the normal path. That one is cleared at its own second time.
    """
    redrafted = TAG + ('def availability(stock):\n'
                       '    return "out-of-stock" if stock <= 0 else "in-stock"\n')
    strict = GOOD.replace(
        'assert badge(0) == "out-of-stock"',
        'assert badge(0) == "out-of-stock"\n    assert "<= 0" in (\n'
        '        Path(__file__).resolve().parents[1] / "scripts/x.py").read_text()')
    old = '"out-of-stock" if stock <= 0 else "in-stock"'
    sold_out = _at(old, '"in-stock"')
    second, third = ('"gone" if stock <= 0 else "in-stock"', '"lost" if stock <= 0 else "in-stock"')

    seen = rr.run(
        install, tmp_path, [GOOD, strict],
        [{STOCKED: "first"},
         {STOCKED: _at(old, second), SOLD_OUT: sold_out},
         {STOCKED: _at(old, third)}],
        codes=[{_answers.SOURCE_PATH: CODE}, {_answers.SOURCE_PATH: redrafted}])

    assert (seen.outcome.status, seen.outcome.gate.gate_id) == ("waiting_human", rr.WRONG_GATE)
    assert seen.reset_names() == [STOCKED]
    assert _writers_before_each_reset(seen) == [3], seen.roles()
    asked = seen.calls("test-breaker")[-1]["assignment"]["wrong_versions"]
    assert asked[0]["previous_alteration"] == _at(old, second)
    question = seen.question()
    assert f"First alteration:\n  path: scripts/x.py\n  old: {old}\n  new: {second}" in question
    assert f"New alteration:\n  path: scripts/x.py\n  old: {old}\n  new: {third}" in question
    assert rr.altered("first") not in question


def test_a_pin_this_run_did_not_prepare_is_never_cleared(install, tmp_path):
    # covers: DK-900b-1-xvi
    # angle: discrimination
    """The work already holds a pin for the name; no test of this run notices it."""
    seen = rr.run(install, tmp_path, [GOOD], [{}], pinned={STOCKED: rr.first("gone")})

    assert (seen.outcome.status, seen.outcome.gate.gate_id) == ("waiting_human", rr.WRONG_GATE)
    assert [item["name"] for item in seen.calls("test-breaker")[0]["assignment"]
            ["wrong_versions"]] == [SOLD_OUT]
    assert len(seen.calls("test-writer")) == 4
    assert seen.reset_names() == []
    assert seen.pins()[STOCKED]["replacements"] == rr.first("gone")


def test_a_further_key_in_the_preparers_replacement_does_not_switch_it_off(install, tmp_path):
    # covers: DK-900b-1-xvi
    # angle: boundary
    wordy = [{**rr.first("gone")[0], "why": "does what the name says"}]

    seen = rr.run(install, tmp_path, [GOOD], [{STOCKED: wordy}, {}])

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    assert seen.reset_names() == [STOCKED]
    asked = seen.calls("test-breaker")[1]["assignment"]["wrong_versions"]
    assert asked[0]["previous_alteration"] == rr.first("gone")


def test_nothing_is_cleared_when_the_tests_are_not_drafted_again(install, tmp_path):
    # covers: DK-900b-1-xvi
    # angle: boundary
    """The sold-out version goes unnoticed a second time after the third return of the tests."""
    seen = rr.run(install, tmp_path, [GOOD, GOOD, WEAK],
                  [{STOCKED: "gone", SOLD_OUT: "lost"}, {STOCKED: "vanished"}])

    assert (seen.outcome.status, seen.outcome.gate.gate_id) == ("waiting_human", rr.WRONG_GATE)
    assert len(seen.calls("test-writer")) == 4
    assert seen.reset_names() == [STOCKED]
    assert seen.pins()[SOLD_OUT]["replacements"] == rr.first("lost")


def test_another_version_owed_at_that_moment_is_prepared_with_it(install, tmp_path):
    # covers: DK-900b-1-xvi
    # angle: seam
    """The sold-out version's first alteration sits on a line its test never runs: it is not
    pinned, so it is owed again when the other one is prepared a second time.
    """
    branches = TAG + ('def availability(stock):\n    if stock > 0:\n'
                      '        return "in-stock"\n    return "out-of-stock"\n')
    stocked_line, sold_line = '        return "in-stock"', '    return "out-of-stock"'
    replies = [
        {STOCKED: _at(stocked_line, '        return "in" + "-stock"'),
         SOLD_OUT: _at(stocked_line, '        return "never-run"')},
        {STOCKED: _at(stocked_line, '        return "out-of-stock"'),
         SOLD_OUT: _at(sold_line, '    return "in-stock"')}]

    seen = rr.run(install, tmp_path, [GOOD], replies, codes=[{_answers.SOURCE_PATH: branches}])

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    assert seen.reset_names() == [STOCKED]
    asked = seen.calls("test-breaker")[1]["assignment"]["wrong_versions"]
    assert {item["name"]: "previous_alteration" in item for item in asked} == {
        STOCKED: True, SOLD_OUT: False}
