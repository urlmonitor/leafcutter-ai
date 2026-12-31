"""DK-900d-2-v through a whole planning run: the test designer's fields are written by code.

The run starts and drives as in production. The other steps use the scripted stand-in; the test
designer's step uses the claude provider over a stubbed ``claude``, so no model is called.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from kernel.standalone_agent.ba import claude_host
from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.asked_again import _stub as stub
from tests.kernel.integration.planning_run.edit.test_dk_900d_3_other_gates import _hand_back

pytestmark = pytest.mark.shared_layout_reader

HARD = "It returns {a: b}, not more: see line 2 # really"


def _entry(record: dict) -> dict:
    clauses = [e["clause"] for e in record["test_intent"] if e["needs_test"]]
    return {
        "id": record["id"],
        "test_spec": [{
            "name": f"test_{number}", "target_dir": "unit_tests/shop/", "framework": "pytest",
            "type": "unit", "angle": "reachability", "proves_clause": clause,
            "code_file": _answers.SOURCE_FILE} for number, clause in enumerate(clauses)],
        "test_design_opened_files": [_answers.SOURCE_FILE],
        "file_findings": [{"file": _answers.SOURCE_FILE, "verdict": "consistent",
                           "line_range": None, "found_in": None, "reason": HARD}],
        "file_findings_opened_files": [_answers.SOURCE_FILE],
    }


def _to_the_designer(project: Any, monkeypatch: Any, change: Any = None) -> tuple[Any, list[dict]]:
    """Drive a run to the gate after the test designer; ``change`` edits an answer by number."""
    calls: list[dict] = []

    def run(argv: Any, **kwargs: Any) -> Any:
        sent, _ = json.JSONDecoder().raw_decode(kwargs["input"])  # drafts may follow it
        prompt = Path(argv[argv.index("--system-prompt-file") + 1])
        calls.append({**sent, "system": prompt.read_text(encoding="utf-8")})
        assert len(calls) < 6, "the step is asked again and again"
        answer = {"records": [_entry(record) for record in sent["records"]], "anomalies": []}
        if change:
            change(answer, len(calls))
        return subprocess.CompletedProcess(argv, 0, json.dumps(stub.envelope(answer, 1)), "")

    sup.scenario(project, monkeypatch)
    monkeypatch.setattr(claude_host, "find_claude", lambda: "claude")
    monkeypatch.setattr(claude_host, "subprocess", SimpleNamespace(
        run=run, TimeoutExpired=subprocess.TimeoutExpired))
    project.settings.write_text(json.dumps({
        "default": {"provider": "scripted", "model_tier": "tier-under-test"},
        "steps": {"author_test_design": {"provider": "claude", "model_tier": "smart"}},
    }), encoding="utf-8")
    outcome = sup.advance_to(project, sup.start(project), "itpo")
    return sup.answer(project, outcome), calls


def test_the_gate_shows_records_that_differ_only_in_the_designers_fields(project, monkeypatch):
    # covers: DK-900d-2-v
    # angle: reachability
    outcome, calls = _to_the_designer(project, monkeypatch)

    assert (outcome.status, outcome.gate and outcome.gate.stage) == (
        "waiting_human", "test_design"), project.record().failure
    assert len(calls) == 1
    drafts = project.workspace / outcome.gate.draft_dir
    for record in calls[0]["records"]:
        (path,) = project.records()[record["id"]]
        stored = path.read_bytes()
        drafted = (drafts / path.name).read_bytes()
        assert drafted.startswith(stored), "a field the designer does not own was rewritten"
        data = yaml.safe_load(drafted)
        assert data["file_findings"][0]["reason"] == HARD
        assert data["test_design_authorship"]["step"] == "test-designer"


def test_a_draft_handed_back_is_wanted_as_whole_fields_not_as_files(project, monkeypatch):
    # covers: DK-900d-2-v
    # angle: discrimination
    outcome, calls = _to_the_designer(project, monkeypatch)

    again = _hand_back(project, outcome, "edit")

    assert (again.status, len(calls)) == ("waiting_human", 2), project.record().failure
    assert "Always return your fields whole" in calls[1]["system"]
    assert "every file whole" not in calls[1]["system"]


def test_an_answer_of_another_form_is_asked_for_once_more_with_the_place(project, monkeypatch):
    # covers: DK-900d-2-v
    # angle: failure
    def spoil(answer: dict, number: int) -> None:
        if number == 1:
            answer["records"][0]["test_spec"] = "- name: test_x"

    outcome, calls = _to_the_designer(project, monkeypatch, spoil)

    assert (outcome.status, len(calls)) == ("waiting_human", 2), project.record().failure
    assert "test_spec" in calls[1]["goal"].split("## refused_answer", 1)[1]


def test_a_record_left_out_is_asked_for_and_never_filled_in(project, monkeypatch):
    # covers: DK-900d-2-iv
    # covers: DK-900d-2-v
    # angle: discrimination
    dropped: list[str] = []

    def leave_out(answer: dict, number: int) -> None:
        if number == 1:
            dropped.append(answer["records"].pop()["id"])

    outcome, calls = _to_the_designer(project, monkeypatch, leave_out)

    assert (outcome.status, len(calls)) == ("waiting_human", 2), project.record().failure
    told = calls[1]["goal"].split("## refused_answer", 1)[1]
    assert f"Missing: {dropped[0]}" in told
    assert all(record["id"] in told.split("Return the complete set again")[1]
               for record in calls[0]["records"])


def test_a_forgotten_finding_goes_back_to_the_designer(project, monkeypatch):
    # covers: DK-900d-2-iv
    # covers: DK-900d-2-v
    # angle: seam
    """The second stop of gr-plan-44367959, with the real rule check."""
    def forget(answer: dict, number: int) -> None:
        if number == 1:
            answer["records"][0].update(file_findings=[], file_findings_opened_files=[])

    outcome, calls = _to_the_designer(project, monkeypatch, forget)

    assert (outcome.status, len(calls)) == ("waiting_human", 2), project.record().failure
    assert _answers.SOURCE_FILE in calls[1]["goal"].split("## check_findings", 1)[1]
