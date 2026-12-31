"""DK-700a-5: test-breaker runs through the one shared contract: one answer for every named
wrong version, each replacement held to the writer's own checks.
"""

from __future__ import annotations

import json

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_run as run
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.review_roles import _review_support as rv

pytestmark = pytest.mark.shared_layout_mutator

ROLE = rv.BREAKER
NAMES = [item["name"] for item in rv.owed()]


def _sequential() -> dict:
    """The second replacement's old text exists only after the first is applied."""
    output = rv.alterations()
    output["entries"][0]["replacements"].append(
        {"path": rv.REFRESH, "old": "    if refresh_due:", "new": "    if bool(refresh_due):"})
    return output


GOOD = {
    "one-each": (rv.alterations(), {}),
    "nothing-preparable": (rv.alterations(entries=[rv.unprepared(n) for n in NAMES]), {}),
    "two-steps-on-one-file": (_sequential(), {}),
    "order-differs": (rv.alterations(entries=rv.alterations()["entries"][::-1]), {}),
    "alias-skipped": (rv.alterations(anomalies=["alias skipped: revert the fix"]),
                      {"wrong_versions": [*rv.owed(), {
                          "name": "revert the fix", "files": [rv.REFRESH], "scope": "declared"}]}),
    "deleted-file-in-derived-scope": (rv.alterations(), {"wrong_versions": [
        {**item, "files": [*item["files"], rv.DELETED]} if item["name"] == rv.LATER else item
        for item in rv.owed()]}),
}


def _edit(index: int, **values) -> dict:
    output = rv.alterations()
    output["entries"][index] = {**output["entries"][index], **values}
    return output


def _replace(path: str, old: str, new: str = "    pass") -> dict:
    return _edit(0, replacements=[{"path": path, "old": old, "new": new}])


_ENTRIES = rv.alterations()["entries"]

BAD = {
    "name-dropped": (rv.alterations(entries=_ENTRIES[:-1]), (rv.LATER,)),
    "nothing-answered": (rv.alterations(entries=[]), (rv.DROP, "no alteration")),
    "name-added": (rv.alterations(entries=[*_ENTRIES, rv.unprepared("invented name")]),
                   ("invented name",)),
    "name-reworded": (_edit(0, name=rv.DROP.capitalize()), (rv.DROP, rv.DROP.capitalize())),
    "name-twice": (rv.alterations(entries=[*_ENTRIES, _ENTRIES[0]]), ("more than one",)),
    "old-missing": (_replace(rv.REFRESH, "    if never_written:"), ("not found",)),
    "old-twice": (_replace(rv.REFRESH, "    return None"), ("found 2 times",)),
    "old-empty": (_replace(rv.REFRESH, ""), ("empty",)),
    "file-of-another-name": (_replace(rv.OTHER, "> 9"), ("not in scope",)),
    "file-never-named": (_replace(rv.UNCHANGED, "VALUE = 1"), ("not in scope",)),
    "test-file": (_replace(rv.TEST_FILE, "TEST_ONLY_TOKEN"), ("test file",)),
    "outside-repository": (_replace("../x.py", "a"), ("outside",)),
    "no-reason": (_edit(2, reason=None), ("reason",)),
    "blank-reason": (_edit(2, reason="  "), ("reason",)),
    "no-replacements": (_edit(0, replacements=[]), ("replacements",)),
    "unknown-status": (_edit(0, status="caught"), ("status",)),
    "other-work-key": (rv.alterations(work_key="TQ-1"), ("work key", "work_key")),
    "failure-shape": ({"status": "failed", "blocker_summary": "BLOCKED_SUMMARY_TEXT",
                       "anomalies": []}, ("BLOCKED_SUMMARY_TEXT",)),
}


def test_installed_launcher_runs_the_breaker_and_prepares_nothing_offline(deployed, tmp_path):
    # covers: DK-700a-5
    # angle: reachability
    ws = rv.make_workspace(tmp_path)
    st.put(ws / "assignment.json", json.dumps(rv.assignment(ROLE)))
    before = run.sources(ws)

    receipt = run.launch(deployed, ws, ROLE)

    assert receipt["files"] == [rv.DECISION]
    data = rv.decision(ws)
    assert data["work_key"] == rv.WORK_KEY
    assert [e["name"] for e in data["entries"]] == NAMES
    for entry in data["entries"]:
        assert entry["status"] == "could_not_prepare" and entry["reason"].strip()
        assert entry["replacements"] == []
    assert run.sources(ws) == before


def test_breaker_gets_the_names_and_their_files_and_no_test(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5
    # angle: seam
    ws = rv.make_workspace(tmp_path)
    before = run.sources(ws)

    code, receipt, calls = rv.answer(deployed, ws, rv.assignment(ROLE), rv.alterations(),
                                     monkeypatch, capsys)

    run.assert_completed(code, receipt)
    sent = calls[0]["input"]
    for token in (rv.DROP, rv.LATER, "if refresh_due and retry_due:", "return len(items) > 9",
                  "def guard(x):"):
        assert token in sent, f"the preparer was not given {token!r}"
    assert "TEST_ONLY_TOKEN" not in sent, "the preparer must not see the tests"
    assert run.installed_body(deployed, ROLE) in calls[0]["system"]
    assert rv.decision(ws) == rv.alterations() and run.sources(ws) == before


@pytest.mark.parametrize("case", GOOD)
def test_a_conforming_reply_is_published_unchanged(
    deployed, tmp_path, monkeypatch, capsys, case,
):
    # covers: DK-700a-5
    # angle: boundary
    ws = rv.make_workspace(tmp_path)
    output, overrides = GOOD[case]

    code, receipt, _ = rv.answer(deployed, ws, rv.assignment(ROLE, **overrides), output,
                                 monkeypatch, capsys)

    run.assert_completed(code, receipt)
    assert rv.decision(ws) == output


@pytest.mark.parametrize("case", BAD)
def test_a_reply_that_breaks_a_rule_is_refused(deployed, tmp_path, monkeypatch, capsys, case):
    # covers: DK-700a-5
    # angle: discrimination
    ws = rv.make_workspace(tmp_path)
    rv.ready(deployed, ws, ROLE, monkeypatch, capsys)
    before = run.sources(ws)
    output, words = BAD[case]

    code, receipt, calls = rv.answer(deployed, ws, rv.assignment(ROLE), output,
                                     monkeypatch, capsys, out="results-no")

    run.assert_refused(code, receipt, 4, *words)
    assert calls and run.published(ws / "results-no") == [] and run.sources(ws) == before


def test_assignment_names_and_files_must_be_permitted(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5
    # angle: failure
    ws = rv.make_workspace(tmp_path, extra_base={"vendor/dep.py": "A = 1\n"})
    rv.ready(deployed, ws, ROLE, monkeypatch, capsys)

    def naming(path: str) -> dict:
        return {"wrong_versions": [{"name": rv.DROP, "files": [path], "scope": "declared"}]}

    for overrides, word in (
        ({"wrong_versions": []}, "wrong_versions"), ({"requirement_ids": ["PLT-999z"]}, "PLT-999z"),
        (naming("../outside.py"), "outside"), (naming(".git/config"), ".git"),
        (naming("src/shop/refresh.py."), "refresh.py"), (naming("vendor/dep.py"), "read_roots"),
    ):
        code, receipt, calls = rv.answer(deployed, ws, rv.assignment(ROLE, **overrides),
                                         rv.alterations(), monkeypatch, capsys, out="results-no")
        run.assert_refused(code, receipt, 2, word)
        assert calls == [] and run.published(ws / "results-no") == [], overrides


def test_a_secret_named_as_a_target_is_never_sent(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5
    # angle: failure
    ws = rv.make_workspace(tmp_path, extra_base={"src/.env": "KEY=hunter2-TOKEN\n"})
    rv.ready(deployed, ws, ROLE, monkeypatch, capsys)
    items = [{**rv.owed()[0], "files": [rv.REFRESH, "src/.env"]}, *rv.owed()[1:]]

    code, receipt, calls = rv.answer(
        deployed, ws, rv.assignment(ROLE, wrong_versions=items), rv.alterations(),
        monkeypatch, capsys, out="results-no")

    assert not any("hunter2" in c["input"] for c in calls)
    assert "hunter2" not in json.dumps(receipt)
    if code != 0:
        run.assert_refused(code, receipt, 2, ".env")


def test_a_target_edited_during_the_call_stops_publication(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5
    # angle: failure
    ws = rv.make_workspace(tmp_path)
    rv.ready(deployed, ws, ROLE, monkeypatch, capsys)

    code, receipt, calls = rv.answer(
        deployed, ws, rv.assignment(ROLE), rv.alterations(), monkeypatch, capsys,
        out="results-no", during=lambda: st.put(ws / rv.OTHER, "def full(items):\n    pass\n"))

    run.assert_refused(code, receipt, 4, "changed")
    assert calls and run.published(ws / "results-no") == []
