"""DK-700a-5: what the reviewer may answer. A verdict is complete and every finding points to
a line of the diff; a conforming answer, found or clean or undecided, is published unchanged.
"""

from __future__ import annotations

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_run as run
from unit_tests.standalone_agent.review_roles import _review_support as rv

pytestmark = pytest.mark.shared_layout_mutator

ROLE = rv.REVIEWER
_AT = f"{rv.TARGET}:{rv.CHANGED_LINE}"

GOOD = {
    "clean": rv.verdict(),
    "added-line": rv.verdict(high_findings=[rv.finding()]),
    "context-line": rv.verdict(medium_findings=[rv.finding(line=rv.CHANGED_LINE - 1)]),
    "template-numbering": rv.verdict(high_findings=[f"[H-1] {_AT} \u2014 None is not handled"]),
    "untracked-file": rv.verdict(high_findings=[rv.finding(rv.NEW_FILE, 2)]),
    "four-medium": rv.verdict(medium_findings=[rv.finding()] * 4, low_suppressed_count=7),
    "no-verdict": rv.verdict(verdict_obtained=False, message="The diff is too large to judge."),
}

_NO_VERDICT_FIELD = {k: v for k, v in rv.verdict().items() if k != "verdict_obtained"}

BAD = {
    "judges-nothing": ({"verdict_obtained": True}, ("high_findings", "required")),
    "no-verdict-field": (_NO_VERDICT_FIELD, ("verdict_obtained",)),
    "verdict-is-text": (rv.verdict(verdict_obtained="yes"), ("verdict_obtained", "boolean")),
    "finding-is-object": (rv.verdict(high_findings=[{"file": rv.TARGET}]), ("string",)),
    "negative-count": (rv.verdict(low_suppressed_count=-1), ("low_suppressed_count", "minimum")),
    "no-location": (rv.verdict(high_findings=["The guard is missing."]), ("guard", "line")),
    "location-only": (rv.verdict(high_findings=[_AT]), (rv.TARGET,)),
    "unknown-file": (rv.verdict(high_findings=[rv.finding("src/shop/ghost.py", 1)]),
                     ("ghost.py",)),
    "unchanged-file": (rv.verdict(medium_findings=[rv.finding(rv.UNCHANGED, 1)]),
                       ("unrelated.py",)),
    "line-past-the-end": (rv.verdict(high_findings=[rv.finding(line=999)]), ("999",)),
    "line-zero": (rv.verdict(high_findings=[rv.finding(line=0)]), (f"{rv.TARGET}:0", "line")),
    "line-not-in-diff": (rv.verdict(high_findings=[rv.finding(line=2)]), (f"{rv.TARGET}:2",)),
    "one-bad-among-good": (rv.verdict(high_findings=[rv.finding(), rv.finding(line=999)]),
                           ("999",)),
    "undecided-with-findings": (rv.verdict(verdict_obtained=False, high_findings=[rv.finding()]),
                                ("verdict",)),
    "undecided-without-reason": (rv.verdict(verdict_obtained=False, message=""),
                                 ("message", "reason")),
}


@pytest.mark.parametrize("case", GOOD)
def test_a_conforming_verdict_is_published_unchanged(
    deployed, tmp_path, monkeypatch, capsys, case,
):
    # covers: DK-700a-5
    # angle: criterion
    ws = rv.make_workspace(tmp_path)

    code, receipt, calls = rv.answer(deployed, ws, rv.assignment(ROLE), GOOD[case],
                                     monkeypatch, capsys)

    run.assert_completed(code, receipt)
    assert len(calls) == 1 and receipt["files"] == [rv.DECISION]
    assert rv.decision(ws) == GOOD[case]


@pytest.mark.parametrize("case", BAD)
def test_a_verdict_that_breaks_a_rule_is_refused(deployed, tmp_path, monkeypatch, capsys, case):
    # covers: DK-700a-5
    # angle: discrimination
    ws = rv.make_workspace(tmp_path)
    rv.ready(deployed, ws, ROLE, monkeypatch, capsys)
    output, words = BAD[case]

    code, receipt, calls = rv.answer(deployed, ws, rv.assignment(ROLE), output,
                                     monkeypatch, capsys, out="results-no")

    run.assert_refused(code, receipt, 4, *words)
    assert calls and run.published(ws / "results-no") == []
