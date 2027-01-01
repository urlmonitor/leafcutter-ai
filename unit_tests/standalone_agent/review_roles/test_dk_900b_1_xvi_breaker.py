"""DK-900b-1-xvi: the preparer is told the earlier alteration and that the tests passed with it."""

# criterion: DK-900b-1-xvi
from __future__ import annotations

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_run as run
from unit_tests.standalone_agent.review_roles import _review_support as rv

pytestmark = pytest.mark.shared_layout_mutator

FIRST_NEW = "    if FIRST_ALTERATION_TOKEN:"


def _sent(deployed, tmp_path, monkeypatch, capsys, *, before: bool) -> str:
    """What the real admission sends the preparer for one name, prepared before or not."""
    first = [{"path": rv.REFRESH, "old": rv.CONDITION, "new": FIRST_NEW}]
    item = next(item for item in rv.owed() if item["name"] == rv.DROP)
    if before:
        item = {**item, "previous_alteration": first}
    data = rv.assignment(rv.BREAKER, wrong_versions=[item])
    reply = rv.alterations(entries=[rv.alterations()["entries"][0]])
    code, receipt, calls = rv.answer(deployed, rv.make_workspace(tmp_path), data, reply,
                                     monkeypatch, capsys)
    run.assert_completed(code, receipt)
    return calls[0]["input"]


def test_preparer_is_told_first_alteration(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900b-1-xvi
    # angle: criterion
    sent = _sent(deployed, tmp_path, monkeypatch, capsys, before=True)

    assert "previous_alterations" in sent and FIRST_NEW in sent


def test_preparer_is_told_tests_passed_with_that_alteration(
        deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900b-1-xvi
    # angle: criterion
    sent = _sent(deployed, tmp_path, monkeypatch, capsys, before=True)

    assert "the tests passed with it" in sent and "Do not plant the same thing again" in sent


def test_a_first_preparation_is_told_nothing_of_the_kind(
        deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900b-1-xvi
    # angle: discrimination
    sent = _sent(deployed, tmp_path, monkeypatch, capsys, before=False)

    assert "previous_alterations" not in sent and "the tests passed with it" not in sent
