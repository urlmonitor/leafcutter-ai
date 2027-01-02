"""DK-700a-5: both roles on real content of this repository. A real record with ``must_catch``
entries, the real diff that built it, and the real writer before and after the preparer.
"""

from __future__ import annotations

import json

import pytest
import yaml

from kernel.standalone_agent.families.review import checklist
from unit_tests.standalone_agent.planning_roles import _planning_run as run
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.review_roles import _review_support as rv

pytestmark = pytest.mark.shared_layout_mutator


def test_reviewer_judges_a_real_diff_of_this_repository(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5
    # angle: real_artifact
    before, after = rv.patched_versions()
    ws = tmp_path / "real review"
    st.put(ws / rv.REAL_RECORD, (rv.ROOT / rv.REAL_RECORD).read_text(encoding="utf-8"))
    st.put(ws / rv.REPLY_PY, before)
    rv.init(ws)
    st.put(ws / rv.REPLY_PY, after)
    findings = [
        rv.finding(rv.REPLY_PY, rv.line_of(after, "def _one_object(")),
        rv.finding(rv.REPLY_PY, rv.line_of(after, "    reply.notice = notice")),
    ]
    record = yaml.safe_load((rv.ROOT / rv.REAL_RECORD).read_text(encoding="utf-8"))
    ticked = [rv.ticked(line.id, where=f"{rv.REPLY_PY}:1", why="read in the diff",
                        test=f"{rv.REAL_FILES[-1]}::{rv.REAL_TEST}" if line.id[0] == "C" else "")
              for line in checklist.lines(record, [rv.REPLY_PY])]
    st.put(ws / rv.REAL_FILES[-1], (rv.ROOT / rv.REAL_FILES[-1]).read_text(encoding="utf-8"))
    output = rv.verdict(medium_findings=findings, checklist=ticked)
    data = rv.assignment(rv.REVIEWER, ac=rv.REAL_ID)

    code, receipt, calls = rv.answer(deployed, ws, data, output, monkeypatch, capsys)

    run.assert_completed(code, receipt)
    assert rv.decision(ws) == output
    for token in ("def _holds_object", "TWO_OBJECTS", "test-breaker's reply"):
        assert token in calls[0]["input"]


def test_breaker_reply_to_a_real_owed_list_is_accepted_by_the_real_writer(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5
    # angle: seam
    ws = rv.real_workspace(tmp_path)
    listed = rv.writer(ws, "list")
    items = listed["to_prepare"]
    assert listed["error"] is None and len(items) > 1, listed
    target = next(i["name"] for i in items if rv.REPLY_PY in i["files"])
    old = "    reply.notice = notice\n"
    assert (ws / rv.REPLY_PY).read_text(encoding="utf-8").count(old) == 1, "setup"
    output = {"work_key": rv.REAL_ID, "anomalies": [], "entries": [
        rv.prepared(target, rv.REPLY_PY, old, "    reply.notice = None\n")
        if item["name"] == target else rv.unprepared(item["name"]) for item in items]}
    data = rv.assignment(rv.BREAKER, work_key=rv.REAL_ID, requirement_ids=[rv.REAL_ID],
                         wrong_versions=items)

    code, receipt, calls = rv.answer(deployed, ws, data, output, monkeypatch, capsys)

    run.assert_completed(code, receipt)
    assert "def parse_reply" in calls[0]["input"]
    published = (ws / "results" / rv.DECISION).read_text(encoding="utf-8")
    monkeypatch.undo()  # the faked host replaced subprocess.run, which the writer call needs
    written = rv.writer(ws, "write", "--work-key", rv.REAL_ID, "--reply", "-", reply=published)
    assert written["written"] is True, written
    rows = {e["name"]: e for e in written["entries"]}
    assert rows[target]["status"] == "prepared", rows[target]
    assert written["ignored_reply_names"] == []
    assert json.loads(published) == output
