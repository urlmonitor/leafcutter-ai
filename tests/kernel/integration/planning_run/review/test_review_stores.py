"""DK-900d-1 review: a run never overwrites a stored record or a person's work."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup
from tests.kernel.integration.planning_run.review import _seeds
from tests.kernel.integration.planning_run.review._seeds import seeded

__all__ = ["seeded"]
pytestmark = pytest.mark.shared_layout_reader


def _to_analyst(project, monkeypatch):
    sup.scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)
    return sup.start(project)


def test_new_children_are_numbered_after_the_stored_ones(seeded, monkeypatch):
    # covers: DK-900d-1
    # angle: real_artifact
    project = seeded(_seeds.stored_child)
    child = project.workspace / _seeds.FEATURE / "UXP-920a-1.yaml"
    before = child.read_bytes()

    outcome = _to_analyst(project, monkeypatch)

    assert outcome.status == "waiting_human", project.record().failure
    assert sorted(Path(path).name for path in outcome.gate.paths) == [
        "UXP-920a-2-i.yaml", "UXP-920a-2.yaml", "UXP-920a.yaml"]
    question = project.store().load_interaction(sup.RUN_ID, outcome.gate.interaction_id).question
    assert question.count("(new)") == 2
    assert question.count("(changes a stored record)") == 1, "the parent gets the new child"
    assert "UXP-920a.yaml (changes a stored record)" in question
    sup.answer(project, outcome)
    assert child.read_bytes() == before
    parent = yaml.safe_load((child.parent / "UXP-920a.yaml").read_text(encoding="utf-8"))
    assert set(parent["covered_by"]) >= {"UXP-920a-1", "UXP-920a-2"}


def test_a_proposed_id_that_is_already_stored_stops_the_check(seeded, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    project = seeded(_seeds.stored_child)
    from kernel.standalone_agent.families import ba_family

    real = ba_family.load_parent_meta
    monkeypatch.setattr(ba_family, "load_parent_meta",
                        lambda *args: replace(real(*args), last_child=0))
    child = project.workspace / _seeds.FEATURE / "UXP-920a-1.yaml"
    before = child.read_bytes()

    outcome = _to_analyst(project, monkeypatch)

    failure = project.record().failure
    assert (outcome.status, failure.node, failure.code) == (
        "failed", "check_ba", "proposes_stored_id")
    assert "UXP-920a-1" in failure.remedy and child.read_bytes() == before


def test_a_persons_edits_during_the_check_survive_and_stay_out_of_the_gate(
        project, monkeypatch):
    # covers: DK-900d-1
    # angle: real_artifact
    sup.scenario(project, monkeypatch)
    outcome = sup.start(project)
    record = project.records()["UXP-920a"][0]
    new = project.workspace / "docs/product-truth/my-notes.md"
    _seeds.person_edits(project, monkeypatch, record, new)

    outcome = sup.answer(project, outcome)

    assert outcome.status == "waiting_human", project.record().failure
    assert "two hours" in record.read_text(encoding="utf-8") and new.exists()
    assert not any(path.endswith(("my-notes.md", "UXP-920a.yaml")) and "notes" in path
                   for path in outcome.gate.paths)
    stored = yaml.safe_load(record.read_text(encoding="utf-8"))
    assert stored["id"] == "UXP-920a"
    assert not (project.store().run_dir(sup.RUN_ID) / "t").exists(), "the copy is removed"


def test_a_failed_check_leaves_a_persons_edits_alone(project, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    from kernel.standalone_agent.families.planning import family, records

    monkeypatch.setitem(family.STAGES, "features", family.STAGES["features"]._replace(
        stand_in=records.stand_in_features))
    outcome = sup.start(project)
    record = project.records()["UXP-920a"][0]
    new = record.parent / "UXP-920z-draft.yaml"
    _seeds.person_edits(project, monkeypatch, record, new)

    outcome = sup.answer(project, outcome)

    # The author asked again reads the store, now with the person's unfinished file, and stops.
    assert outcome.status == "failed"
    assert "rule_check_failed" in [
        step.output["code"] for step in project.steps()
        if step.node_id == "check_po" and step.outcome == "failed"]
    assert "two hours" in record.read_text(encoding="utf-8") and new.exists()
    assert not (project.store().run_dir(sup.RUN_ID) / "t").exists(), "removed on failure too"


@pytest.mark.parametrize("stage", ["po", "test_design"])
def test_a_store_file_the_gate_did_not_list_stops_the_approval(seeded, monkeypatch, stage):
    # covers: DK-900d-1
    # angle: failure
    project = seeded(_seeds.generator)
    sup.scenario(project, monkeypatch)
    outcome = sup.advance_to(project, sup.start(project), stage)
    parent = project.records()["UXP-920a"][0]
    parent.write_text(parent.read_text(encoding="utf-8") + "# half-finished\n",
                      encoding="utf-8", newline="\n")
    mine = project.workspace / "docs/acceptance-criteria/ux-prototyping/PRIVATE-notes.yaml"
    mine.write_text("secret: draft\n", encoding="utf-8")
    commits = len(project.commits())

    with pytest.raises(sup.graph().DecisionRefused, match="PRIVATE-notes"):
        sup.answer(project, outcome)

    assert len(project.commits()) == commits and project.record().status.value == "waiting_human"


@pytest.mark.parametrize("where", ["approve", "save"])
def test_a_file_changed_after_the_decision_is_not_committed(seeded, monkeypatch, where):
    # covers: DK-900d-1
    # angle: boundary
    """The check of the step itself, not only the one before the decision is recorded."""
    project = seeded(_seeds.generator)
    sup.scenario(project, monkeypatch)
    stage = "test_design" if where == "approve" else "po"
    outcome = sup.advance_to(project, sup.start(project), stage)
    mine = project.workspace / "docs/acceptance-criteria/ux-prototyping/PRIVATE-notes.yaml"
    from kernel.graphs import plan_feature

    real = plan_feature.record_decision

    def then_edit(*args):
        answer = real(*args)
        mine.write_text("secret: draft\n", encoding="utf-8")
        return answer

    monkeypatch.setattr(plan_feature, "record_decision", then_edit)
    commits = len(project.commits())

    outcome = sup.answer(project, outcome)

    failure = project.record().failure
    node = "approve_acs" if where == "approve" else "save_po"
    assert (outcome.status, failure.node, failure.code) == (
        "failed", node, "unapproved_store_changes")
    assert len(project.commits()) == commits and mine.exists()
