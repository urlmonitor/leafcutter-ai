"""DK-900d-2-vii: the question of a gate shows the notes of the role that drafted.

The run starts and drives as in production; the planner answers over a stubbed ``claude``, the
other roles through their stand-ins. No model is called.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.gives_back.test_dk_900d_2_vi_planner_fields import (
    _to_the_planner,
)

pytestmark = pytest.mark.shared_layout_reader


def _says(*notes: str) -> Any:
    return lambda answer, number: answer.update(anomalies=list(notes))


def _question(project: Any, outcome: Any) -> str:
    return project.store().load_interaction(
        outcome.run_id, outcome.gate.interaction_id).question


def test_the_question_shows_the_planners_notes_as_plain_lines(project, monkeypatch):
    # covers: DK-900d-2-vii
    # angle: reachability
    outcome, _ = _to_the_planner(project, monkeypatch, _says(
        "No path was\ngiven for the shelf.", "", "The label is a guess."))

    lines = _question(project, outcome).splitlines()
    start = lines.index("Notes of the IT-PO:")
    assert lines[start + 1:] == ["- No path was given for the shelf.", "- The label is a guess."]


def test_too_many_notes_are_cut_and_the_rest_is_counted(project, monkeypatch):
    # covers: DK-900d-2-vii
    # angle: boundary
    notes = [f"NOTE-{number:02} " + "x" * 390 for number in range(30)]
    outcome, _ = _to_the_planner(project, monkeypatch, _says(*notes))

    shown = _question(project, outcome).partition("Notes of the IT-PO:\n")[2]
    named = [note for note in notes if note in shown]
    assert named == notes[:len(named)] and 0 < len(named) < 30
    assert f"{30 - len(named)} more notes are left out" in shown
    assert len(shown) < 4000


def test_one_long_note_is_shortened_and_says_so(project, monkeypatch):
    # covers: DK-900d-2-vii
    # angle: boundary
    outcome, _ = _to_the_planner(project, monkeypatch, _says("y" * 5000, "The second note."))

    shown = _question(project, outcome).partition("Notes of the IT-PO:\n")[2]
    first, second = shown.splitlines()
    assert first.startswith("- yyy") and first.endswith("[shortened]") and len(first) < 600
    assert second == "- The second note."


def test_the_covered_gate_shows_the_notes_of_the_triage_and_no_later_gate_does(
        project, monkeypatch):
    # covers: DK-900d-2-vii
    # angle: criterion
    from kernel.standalone_agent.families.planning import family

    sup.scenario(project, monkeypatch, route="covered")
    triage = family.STAGES["triage"]
    monkeypatch.setitem(family.STAGES, "triage", triage._replace(
        stand_in=lambda case: {**triage.stand_in(case), "anomalies": ["Two goals overlap."]}))

    outcome = sup.start(project)

    assert outcome.gate.stage == "covered"
    assert _question(project, outcome).endswith("Notes of the triage:\n- Two goals overlap.")

    later = sup.answer(project, outcome, "force")

    assert later.gate.stage != "covered"
    assert "Notes of" not in _question(project, later), "it reads as before without notes"


def test_a_requirement_held_for_its_files_shows_the_notes_too(project, monkeypatch):
    # covers: DK-900d-2-vii
    # angle: seam
    def no_files(answer: dict, number: int) -> None:
        answer["anomalies"] = ["No path was given."]
        del answer["records"][0]["declared_files"]

    outcome, _ = _to_the_planner(project, monkeypatch, no_files)

    asked = _question(project, outcome)
    assert "cannot be approved" in asked and "- No path was given." in asked
