"""DK-900d-1-viii through a whole planning run: a requirement without files stops at the planner.

The run starts and drives as in production, the planner over a stubbed ``claude``; no model is
called.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.edit.test_dk_900d_3_other_gates import _hand_back
from tests.kernel.integration.planning_run.gives_back.test_dk_900d_2_vi_planner_fields import (
    _to_the_planner,
)

pytestmark = pytest.mark.shared_layout_reader

GONE = "src/shop/not_there.py"
FORBIDDEN = "unit_tests/shop/conftest.py"


def _no_files(record: dict) -> None:
    del record["declared_files"]


def _a_file_that_is_not_there(record: dict) -> None:
    record["declared_files"] = [{"path": GONE, "state": "existing"}]


def _until(last: int, fault: Any) -> Any:
    """An answer whose first record has the fault up to the call of this number."""
    def change(answer: dict, number: int) -> None:
        if number <= last:
            fault(answer["records"][0])

    return change


def _question(project: Any, outcome: Any) -> str:
    return project.store().load_interaction(
        outcome.run_id, outcome.gate.interaction_id).question


@pytest.mark.parametrize("fault, named", [
    (_no_files, "declared_files"), (_a_file_that_is_not_there, GONE)], ids=["none", "not there"])
def test_the_planner_is_asked_once_more_with_the_record_and_the_way_out(
        project, monkeypatch, fault, named):
    # covers: DK-900d-1-viii
    # angle: seam
    outcome, calls = _to_the_planner(project, monkeypatch, _until(1, fault))

    assert (outcome.status, len(calls)) == ("waiting_human", 2), project.record().failure
    told = calls[1]["goal"].split("## refused_answer", 1)[1]
    assert calls[0]["records"][0]["id"] in told and named in told and "to_be_created" in told
    assert outcome.gate.choices == ("approve", "edit", "cancel")
    assert "cannot be approved" not in _question(project, outcome)


@pytest.mark.parametrize("fault, named", [
    (_no_files, "declared_files"), (_a_file_that_is_not_there, GONE)], ids=["none", "not there"])
def test_a_second_answer_without_files_waits_for_a_person(project, monkeypatch, fault, named):
    # covers: DK-900d-1-viii
    # angle: reachability
    outcome, calls = _to_the_planner(project, monkeypatch, _until(2, fault))

    record = project.record()
    assert (outcome.status, outcome.gate.stage, record.failure) == ("waiting_human", "itpo", None)
    assert len(calls) == 2, "the planner is asked once more, not again and again"
    asked = _question(project, outcome)
    ac_id = calls[0]["records"][0]["id"]
    assert "cannot be approved" in asked and ac_id in asked and named in asked
    drafts = project.workspace / outcome.gate.draft_dir
    assert (drafts / f"{ac_id}.yaml").is_file(), "the person sees what was drafted"
    assert "test-designer" not in project.roles()


def test_the_waiting_gate_takes_no_approval(project, monkeypatch):
    # covers: DK-900d-1-viii
    # angle: failure
    outcome, _ = _to_the_planner(project, monkeypatch, _until(2, _no_files))

    assert outcome.gate.choices == ("edit", "cancel")
    with pytest.raises(sup.graph().DecisionRefused):
        sup.answer(project, outcome)
    assert "test-designer" not in project.roles() and not project.store_changes()


def test_the_files_a_person_names_bring_the_run_to_the_test_designer(project, monkeypatch):
    # covers: DK-900d-1-viii
    # angle: criterion
    outcome, calls = _to_the_planner(project, monkeypatch, _until(2, _no_files))

    again = _hand_back(project, outcome, "edit", "The change is in src/shop/availability.py.")

    assert (again.status, again.gate.stage) == ("waiting_human", "itpo"), project.record().failure
    assert again.gate.choices == ("approve", "redraft", "cancel")
    assert "src/shop/availability.py." in calls[2]["goal"]
    assert "## file_proposals\n" in calls[2]["goal"], "a later draft gets the proposals too"
    assert "cannot be approved" not in _question(project, again)

    assert sup.answer(project, again).gate.stage == "test_design", project.record().failure


def test_a_draft_with_a_forbidden_file_does_not_wait_for_a_person(project, monkeypatch):
    # covers: DK-900d-1-viii
    # angle: discrimination
    asked: list[str] = []

    def forbidden_and_missing(answer: dict, number: int) -> None:
        first, second = answer["records"][:2]
        first["declared_files"] = [{"path": FORBIDDEN, "state": "to_be_created"}]
        _no_files(second)
        asked[:] = [*asked, second["id"]]

    with pytest.raises(AssertionError, match="output_rejected"):  # the run waits at no gate
        _to_the_planner(project, monkeypatch, forbidden_and_missing)

    record = project.record()
    assert (record.status.value, record.failure.node) == ("failed", "author_itpo")
    assert len(asked) == 2, "the planner is asked once more, as for every refused answer"
    told = record.failure.remedy
    assert FORBIDDEN in told and f"{asked[0]}: declared_files is missing" in told, told
    assert "test-designer" not in project.roles()
