"""DK-700a-5: pr-reviewer runs through the one shared contract.

Offline: the scripted backend through the installed launcher, and the Claude path with a local
fake at the native process boundary. The diff is taken by the runner from a real repository.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import jsonschema
import pytest

from unit_tests.standalone_agent.planning_roles import _planning_run as run
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.review_roles import _review_support as rv

pytestmark = pytest.mark.shared_layout_mutator

ROLE = rv.REVIEWER


def _fast_lane_review_schema() -> dict:
    """The REVIEW_SCHEMA literal of the real consumer, evaluated by node."""
    text = (rv.ROOT / "templates/workflows-js/fast-lane-ship.js").read_text(encoding="utf-8")
    literal = re.search(r"^const REVIEW_SCHEMA = (\{.*?^\});", text, re.MULTILINE | re.DOTALL)
    node = shutil.which("node")
    assert literal and node, "setup: REVIEW_SCHEMA and node are needed"
    done = subprocess.run([node, "-e", f"console.log(JSON.stringify({literal.group(1)}))"],
                          capture_output=True, encoding="utf-8", check=True, timeout=120)
    return json.loads(done.stdout)


def test_installed_launcher_runs_the_reviewer_and_claims_no_verdict_offline(deployed, tmp_path):
    # covers: DK-700a-5
    # angle: reachability
    ws = rv.make_workspace(tmp_path)
    st.put(ws / "assignment.json", json.dumps(rv.assignment(ROLE)))
    before = run.sources(ws)

    receipt = run.launch(deployed, ws, ROLE)

    assert receipt["files"] == [rv.DECISION]
    data = rv.decision(ws)
    jsonschema.validate(data, _fast_lane_review_schema())
    assert data["verdict_obtained"] is False, "an offline stand-in judged nothing"
    assert data["high_findings"] == [] and data["message"].strip()
    assert run.sources(ws) == before


def test_reviewer_gets_requirement_diff_and_changed_files_of_the_base(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5
    # angle: seam
    ws = rv.make_workspace(tmp_path)
    before, index = run.sources(ws), (ws / ".git/index").read_bytes()

    code, receipt, calls = rv.answer(deployed, ws, rv.assignment(ROLE), rv.good(ROLE),
                                     monkeypatch, capsys)

    run.assert_completed(code, receipt)
    assert len(calls) == 1
    sent = calls[0]["input"]
    for token in ("CRITERION_TOKEN", "ADDED_TOKEN", "REMOVED_ONLY_TOKEN", "UNTRACKED_TOKEN",
                  "FAR_UNCHANGED_TOKEN", rv.DELETED, rv.NEW_FILE):
        assert token in sent, f"the reviewer was not given {token}"
    assert "VALUE = 1" not in sent, "an unchanged file is not a changed file"
    assert run.installed_body(deployed, ROLE) in calls[0]["system"]
    argv = calls[0]["argv"]
    assert argv[argv.index("--tools") + 1] == "", "the template's tools must not reach the host"
    assert rv.decision(ws) == rv.good(ROLE)
    assert run.sources(ws) == before and (ws / ".git/index").read_bytes() == index


def test_a_named_base_covers_committed_and_uncommitted_work(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5
    # angle: discrimination
    ws = rv.make_workspace(tmp_path)
    rv.commit(ws, "the work")
    data = rv.assignment(ROLE, base="origin/main")

    code, receipt, calls = rv.answer(deployed, ws, data, rv.good(ROLE), monkeypatch, capsys)

    run.assert_completed(code, receipt)
    assert "REMOVED_ONLY_TOKEN" in calls[0]["input"] and "UNTRACKED_TOKEN" in calls[0]["input"]
    code, receipt, calls = rv.answer(deployed, ws, rv.assignment(ROLE), rv.verdict(),
                                     monkeypatch, capsys, out="results-no")
    run.assert_refused(code, receipt, 2, "diff", "change")
    assert calls == [], "a base with no difference leaves nothing to judge"


def test_the_diff_starts_at_the_merge_base_of_a_moved_base(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5
    # angle: discrimination
    ws = rv.make_workspace(tmp_path, changed=False)
    rv.git(ws, "checkout", "-q", "-b", "moved")
    st.put(ws / rv.UNCHANGED, "VALUE = 2  # MAIN_ONLY_TOKEN\n")
    rv.commit(ws, "someone else's work")
    rv.git(ws, "update-ref", "refs/remotes/origin/main", "HEAD")
    rv.git(ws, "checkout", "-q", "work")
    st.put(ws / rv.TARGET, rv.AFTER)

    code, receipt, calls = rv.answer(deployed, ws, rv.assignment(ROLE, base="origin/main"),
                                     rv.good(ROLE), monkeypatch, capsys)

    run.assert_completed(code, receipt)
    assert "ADDED_TOKEN" in calls[0]["input"]
    assert "MAIN_ONLY_TOKEN" not in calls[0]["input"] and rv.UNCHANGED not in calls[0]["input"]


def test_a_base_without_a_common_ancestor_is_refused(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5
    # angle: failure
    ws = rv.make_workspace(tmp_path)
    rv.ready(deployed, ws, ROLE, monkeypatch, capsys)
    monkeypatch.undo()
    orphan = rv.git(ws, "commit-tree", "HEAD^{tree}", "-m", "unrelated history").strip()

    code, receipt, calls = rv.answer(deployed, ws, rv.assignment(ROLE, base=orphan),
                                     rv.verdict(), monkeypatch, capsys, out="results-no")

    run.assert_refused(code, receipt, 2, "common ancestor")
    assert calls == [] and run.published(ws / "results-no") == []


def test_external_diff_configuration_does_not_replace_the_diff(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5
    # angle: failure
    ws = rv.make_workspace(tmp_path)
    rv.git(ws, "config", "diff.external", "no-such-diff-program")

    code, receipt, calls = rv.answer(deployed, ws, rv.assignment(ROLE), rv.good(ROLE),
                                     monkeypatch, capsys)

    run.assert_completed(code, receipt)
    assert "REMOVED_ONLY_TOKEN" in calls[0]["input"]


def test_requirement_base_and_workspace_must_resolve(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5
    # angle: failure
    ws = rv.make_workspace(tmp_path)
    rv.ready(deployed, ws, ROLE, monkeypatch, capsys)
    before = run.sources(ws)
    for overrides, word in (
        ({"base": "no-such-ref"}, "no-such-ref"), ({"base": "--output=stolen.txt"}, "base"),
        ({"base": None}, "base"), ({"ac": "PLT-999z"}, "PLT-999z"), ({"ac": "../PLT"}, "ac"),
        ({"diff": "--- a/x\n+++ b/x\n"}, "diff"),
        ({"changed_files": [rv.UNCHANGED]}, "changed_files"),
    ):
        code, receipt, calls = rv.answer(deployed, ws, rv.assignment(ROLE, **overrides),
                                         rv.verdict(), monkeypatch, capsys, out="results-no")
        run.assert_refused(code, receipt, 2, word)
        assert calls == [] and run.published(ws / "results-no") == [], overrides
    assert run.sources(ws) == before and not list(tmp_path.rglob("stolen.txt"))
    (ws / ".git").rename(tmp_path / "moved-git")
    code, receipt, calls = rv.answer(deployed, ws, rv.assignment(ROLE), rv.verdict(),
                                     monkeypatch, capsys, out="results-no")
    run.assert_refused(code, receipt, 2, "git")
    assert calls == []


def test_changed_file_outside_the_read_roots_is_refused_not_skipped(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5
    # angle: discrimination
    ws = rv.make_workspace(tmp_path, extra_base={"vendor/dep.py": "A = 1\n"})
    rv.ready(deployed, ws, ROLE, monkeypatch, capsys)
    st.put(ws / "vendor/dep.py", "A = 2  # OUTSIDE_TOKEN\n")

    code, receipt, calls = rv.answer(deployed, ws, rv.assignment(ROLE), rv.verdict(),
                                     monkeypatch, capsys, out="results-no")

    run.assert_refused(code, receipt, 2, "vendor/dep.py", "read_roots")
    assert calls == [] and "OUTSIDE_TOKEN" not in receipt["error"]


def test_a_changed_secret_file_never_leaves_and_is_not_passed_over_silently(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5
    # angle: failure
    ws = rv.make_workspace(tmp_path, extra_base={"src/.env": "KEY=old-value\n"})
    rv.ready(deployed, ws, ROLE, monkeypatch, capsys)
    st.put(ws / "src/.env", "KEY=hunter2-TOKEN\n")

    code, receipt, calls = rv.answer(deployed, ws, rv.assignment(ROLE), rv.verdict(),
                                     monkeypatch, capsys, out="results-no")

    assert not any("hunter2" in c["input"] or "old-value" in c["input"] for c in calls)
    assert "hunter2" not in json.dumps(receipt)
    if code == 0:
        assert ".env" in json.dumps(rv.decision(ws, "results-no")["anomalies"])
    else:
        run.assert_refused(code, receipt, 2, ".env")


@pytest.mark.parametrize("edited", [rv.TARGET, "src/shop/late.py"], ids=["edit", "new-file"])
def test_a_change_during_the_review_stops_publication(
    deployed, tmp_path, monkeypatch, capsys, edited,
):
    # covers: DK-700a-5
    # angle: failure
    ws = rv.make_workspace(tmp_path)
    rv.ready(deployed, ws, ROLE, monkeypatch, capsys)

    code, receipt, calls = rv.answer(
        deployed, ws, rv.assignment(ROLE), rv.verdict(), monkeypatch, capsys, out="results-no",
        during=lambda: st.put(ws / edited, "LATE = 1\n"))

    run.assert_refused(code, receipt, 4, "changed")
    assert calls and run.published(ws / "results-no") == []
