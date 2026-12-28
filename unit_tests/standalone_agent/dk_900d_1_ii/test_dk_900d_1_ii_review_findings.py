"""DK-900d-1-ii: what a review of the flow-less assignment found.

# covers: DK-900d-1-ii

Ids of every stored form are read from the request, every stored requirement below the parent
is sent, and the draft/lint loop refuses an assignment without a flow before any model call.
"""
import json

import pytest

from kernel.standalone_agent import runner
from kernel.standalone_agent.ba_lint import ba_lint_loop
from kernel.standalone_agent.errors import AdmissionError
from unit_tests.standalone_agent.dk_700f_5 import _lint_support as lint
from unit_tests.standalone_agent.dk_900d_1_ii._flowless_support import (
    answer, assignment_of, entry, put, run_once,
)


def _sent(deployed, workspace, tmp_path, monkeypatch, goal, relates=None):
    """Run a live flow-less assignment with ``goal``; return the run and the evidence sent."""
    assignment = assignment_of(workspace)
    assignment["goal"] = goal
    run = run_once(deployed, workspace, tmp_path, monkeypatch, assignment=assignment,
                   provider="claude", response=answer([entry("a", "", relates)]))
    assert len(run.calls) == 1, f"the role was not asked: {run.exc!r}"
    return run, json.loads(run.calls[0].evidence)


@pytest.mark.parametrize("named_id", ["KM-ADM-005", "KM-DBF-001", "ACD-400e-1a"])
def test_a_named_stored_id_of_any_form_is_supplied(
        named_id, deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900d-1-ii
    # angle: boundary
    put(workspace, named_id, "L2", "Named elsewhere")
    run, sent = _sent(deployed, workspace, tmp_path, monkeypatch, f"Repair {named_id}.", [named_id])
    assert [item["id"] for item in sent["named"]] == [named_id]
    assert run.exc is None, f"a relation to the supplied record was refused: {run.exc}"


def test_a_named_id_followed_by_a_hyphenated_word_is_supplied(
        deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900d-1-ii
    # angle: boundary
    put(workspace, "DK-100a-1", "L2", "Kept output")
    put(workspace, "DK-100a-1-i", "L3", "Its child")
    _, sent = _sent(deployed, workspace, tmp_path, monkeypatch, "Keep the DK-100a-1-style output.")
    assert [item["id"] for item in sent["named"]] == ["DK-100a-1"]


def test_the_longest_stored_id_is_the_named_one(deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900d-1-ii
    # angle: discrimination
    put(workspace, "DK-100a-1", "L2", "Parent of the named one")
    put(workspace, "DK-100a-1-i", "L3", "The named one")
    _, sent = _sent(deployed, workspace, tmp_path, monkeypatch, "Repair DK-100a-1-i and DK-100a.")
    assert [item["id"] for item in sent["named"]] == ["DK-100a-1-i"]


def test_every_stored_requirement_below_the_parent_is_sent_whatever_its_id_form(
        deployed, workspace, tmp_path, monkeypatch):
    # covers: DK-900d-1-ii
    # angle: boundary
    for rid, level in (("UXP-920a-1", "L2"), ("UXP-920a-1a", "L3"), ("UXP-920a-1-i-a", "L3")):
        put(workspace, rid, level, rid)
    _, sent = _sent(deployed, workspace, tmp_path, monkeypatch, "Extend the parent.")
    assert {item["id"] for item in sent["children"]} == {
        "UXP-920a-1", "UXP-920a-1a", "UXP-920a-1-i-a"}


@pytest.mark.parametrize("resumed", [False, True], ids=["first-run", "resume"])
def test_the_lint_loop_refuses_a_flowless_assignment_before_any_model_call(
        resumed, deployed, tmp_path, monkeypatch):
    # covers: DK-900d-1-ii
    # angle: failure
    workspace, base = lint.make_repo(tmp_path)
    calls = []
    real = runner.run_provider

    def counting(*args, **kwargs):
        calls.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(runner, "run_provider", counting)
    evidence = tmp_path / "evidence"
    if resumed:
        evidence.mkdir()
        (evidence / "round-1.json").write_text(json.dumps(
            {"round_index": 1, "input_fingerprint": "of-a-flow-run",
             "disposition": "rejected-with-evidence"}), encoding="utf-8")
    with pytest.raises(AdmissionError, match="(?i)lint loop.*flow"):
        ba_lint_loop.run_ba_lint_loop(
            assignment_of(workspace), workspace=workspace, install_root=deployed,
            output_dir=workspace / "results", evidence_dir=evidence, base=base, scope=lint.SCOPE)
    assert calls == [], "no model call may be made"
