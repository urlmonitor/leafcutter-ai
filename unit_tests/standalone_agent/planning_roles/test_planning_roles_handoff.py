"""DK-700a-5-x: it-po and test-designer start only on a handoff that the store bears out.

What this check proves: the named records are stored, at exactly the content handed over, in
the state the upstream stage leaves them in. It does not prove who called, or that a workflow
ran: the caller of a standalone run is not authenticated.
"""

from __future__ import annotations

from collections.abc import Callable
import json
from pathlib import Path

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_run as run
from unit_tests.standalone_agent.planning_roles import _planning_store as st

pytestmark = pytest.mark.shared_layout_mutator

ROLES = [st.ITPO, st.DESIGNER]
ACCEPTED = "accepted"


def _with_handoff(**changes) -> Callable[[Path, str], dict]:
    def build(workspace: Path, role: str) -> dict:
        return {"handoff": {**st.handoff(workspace, role), **changes}}

    return build


def _changed_after_handoff(workspace: Path, role: str) -> dict:
    handed = st.handoff(workspace, role)
    st.write_record(workspace, {**st.stored(workspace, st.L2_IDS[1]), "title": "Changed since"})
    return {"handoff": handed}


def _rehashed(edit: Callable[[dict], object]) -> Callable[[Path, str], dict]:
    """Store a record the upstream stage could not have left, then hash exactly that."""
    def build(workspace: Path, role: str) -> dict:
        data = st.stored(workspace, st.L2_IDS[0])
        edit(data)
        st.write_record(workspace, data)
        return {"handoff": st.handoff(workspace, role)}

    return build


def _unknown_record(workspace: Path, role: str) -> dict:
    handed = st.handoff(workspace, role)
    handed["records"][0]["id"] = "PLT-100a-9"
    return {"handoff": handed}


def _composite(workspace: Path, role: str) -> dict:
    return {"handoff": st.handoff(workspace, role, ("PLT-100a",))}


def _report(edit: Callable[[dict], object]) -> Callable[[Path, str], dict]:
    def build(workspace: Path, role: str) -> dict:
        data = st.read_json(workspace / st.PRE_PASS)
        edit(data)
        st.put(workspace / st.PRE_PASS, json.dumps(data))
        return {}

    return build


#: rule -> (roles, builder of the assignment change, a word the refusal must name)
CASES: dict[str, tuple[list[str], Callable[[Path, str], dict], str]] = {
    "absent": (ROLES, lambda w, r: {"handoff": None}, "handoff"),
    "a-bare-claim": (ROLES, lambda w, r: {"handoff": {"from_role": st.HANDOFF_FROM[r]}},
                     "handoff"),
    "no-records": (ROLES, _with_handoff(records=[]), "handoff"),
    "wrong-stage": (ROLES, _with_handoff(from_role=st.OWNER), "handoff"),
    "record-changed-since": (ROLES, _changed_after_handoff, "handoff"),
    "record-not-stored": (ROLES, _unknown_record, "handoff"),
    "composite-record": (ROLES, _composite, "handoff"),
    "not-written-by-the-ba": ([st.ITPO], _rehashed(lambda d: d.update(origin_agent=st.OWNER)),
                              "handoff"),
    "never-planned": ([st.DESIGNER], _rehashed(lambda d: d.pop("test_intent")), "handoff"),
    "not-yet-reviewed": ([st.DESIGNER], _rehashed(lambda d: d.update(readiness="draft")),
                         "handoff"),
    "no-pre-pass": ([st.DESIGNER], lambda w, r: {"pre_pass_report": None}, "pre_pass_report"),
    "pre-pass-of-another-batch": ([st.DESIGNER], _report(lambda d: d.update(batch=["PLT-9z-1"])),
                                  "pre_pass"),
    "pre-pass-misstates-a-file": ([st.DESIGNER], _report(
        lambda d: d["records"][0]["declared_files"][0].update(path="src/shop/other.py")),
        "pre_pass"),
}


@pytest.mark.parametrize("rule,role", [(rule, role) for rule, case in CASES.items()
                                       for role in case[0]])
def test_handoff_the_store_does_not_bear_out_is_refused_before_any_provider(
    deployed, tmp_path, monkeypatch, capsys, rule, role,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    workspace = st.build_workspace(tmp_path, role)
    good = run.reply(*checks.good_parts(workspace, role))
    calls = run.fake_claude(monkeypatch, good)
    run.assert_completed(*run.cli_run(deployed, workspace, role, monkeypatch, capsys))
    calls.clear()

    _, build, word = CASES[rule]
    changes = build(workspace, role)
    before = run.sources(workspace)
    code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                output="results-no", **changes)

    run.assert_refused(code, receipt, 2, word)
    assert calls == [], "no provider may start on an unverified handoff"
    assert run.published(workspace / "results-no") == []
    assert run.sources(workspace) == before


@pytest.mark.parametrize("role", [r for r in st.NEW_ROLES if r not in st.HANDOFF_FROM])
def test_a_role_without_a_handoff_rule_takes_no_handoff(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-x
    # angle: boundary
    workspace = st.build_workspace(tmp_path, role)
    calls = run.fake_claude(monkeypatch, run.reply(*checks.good_parts(workspace, role)))
    run.assert_completed(*run.cli_run(deployed, workspace, role, monkeypatch, capsys))
    calls.clear()
    borrowed = st.handoff(workspace, st.ITPO)
    code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                output="results-no", handoff=borrowed)
    run.assert_refused(code, receipt, 2, "handoff")
    assert calls == [] and run.published(workspace / "results-no") == []


@pytest.mark.parametrize("role,field", [
    (st.MOCK_DATA, "classification"), (st.MOCKUP, "mock_data"), (st.FLOW, "mockups"),
])
def test_missing_upstream_result_is_refused_before_any_provider(
    deployed, tmp_path, monkeypatch, capsys, role, field,
):
    # covers: DK-700a-5-x
    # angle: failure
    workspace = st.build_workspace(tmp_path, role)
    calls = run.fake_claude(monkeypatch, run.reply(*checks.good_parts(workspace, role)))
    run.assert_completed(*run.cli_run(deployed, workspace, role, monkeypatch, capsys))
    calls.clear()
    absent = {"classification": "upstream/absent.json", "mock_data": "plant-shop/absent",
              "mockups": ["plant-shop/absent"]}[field]
    code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                output="results-no", **{field: absent})
    run.assert_refused(code, receipt, 2, "absent")
    assert calls == [] and run.published(workspace / "results-no") == []


@pytest.mark.parametrize("role", [st.MOCK_DATA, st.MOCKUP, st.FLOW])
def test_a_classification_that_does_not_dispatch_the_role_is_refused(
    deployed, tmp_path, monkeypatch, capsys, role,
):
    # covers: DK-700a-5-x
    # angle: failure
    workspace = st.build_workspace(tmp_path, role)
    calls = run.fake_claude(monkeypatch, run.reply(*checks.good_parts(workspace, role)))
    run.assert_completed(*run.cli_run(deployed, workspace, role, monkeypatch, capsys))
    calls.clear()
    nothing = {**st.classification(), "outcome": "none", "dispatch": [], "expected": {
        "needs_flow": False, "needs_mock_data": False, "needs_mockup": False}}
    st.put(workspace / st.CLASSIFICATION, json.dumps(nothing))
    code, receipt = run.cli_run(deployed, workspace, role, monkeypatch, capsys,
                                output="results-no")
    run.assert_refused(code, receipt, 2, "classification", "dispatch")
    assert calls == [] and run.published(workspace / "results-no") == []
