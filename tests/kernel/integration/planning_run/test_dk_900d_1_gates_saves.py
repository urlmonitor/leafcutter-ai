"""DK-900d-1: a gate really stops the run, and a stage save commits exactly what was approved."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader


def test_a_run_waiting_at_a_gate_has_changed_no_store_and_called_no_further_model(
        project, monkeypatch):
    # covers: DK-900d-1
    # angle: criterion
    sup.scenario(project, monkeypatch)
    before = project.head()

    outcome = sup.start(project)

    assert (outcome.status, outcome.gate.gate_id, outcome.gate.stage) == (
        "waiting_human", "gate_mockdata", "mockdata")
    assert list(outcome.gate.paths) == [sup.MOCK_DATA_FILE]
    assert {"approve", "cancel"} <= set(outcome.gate.choices)
    assert project.record().status.value == "waiting_human"
    assert (project.head(), project.store_changes(), project.commits()) == (before, "", [])
    assert project.roles() == ["ac-triage", "pt-classifier", "mock-data-author"]
    assert [s.node_id for s in project.steps()][-1] == "open_gate_mockdata"


def test_cancel_at_a_gate_ends_the_run_and_keeps_only_the_earlier_saves(project, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    outcome = sup.advance_to(project, sup.start(project), "po")

    outcome = sup.answer(project, outcome, "cancel")

    assert (outcome.status, outcome.gate) == ("cancelled", None)
    assert project.record().status.value == "cancelled"
    assert [commit["paths"] for commit in project.commits()] == [[sup.MOCK_DATA_FILE]]
    assert project.store_changes() == ""
    assert "business-analyst" not in project.roles()


@pytest.mark.parametrize("reply", [
    {"gate_id": "gate_po", "action": "approve"},
    {"gate_id": "gate_mockdata", "action": "yes"},
    {"gate_id": "gate_mockdata"},
], ids=["another-gate", "unoffered-action", "no-action"])
def test_a_decision_that_does_not_answer_the_pending_gate_changes_nothing(
        reply, project, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    waiting = sup.start(project)
    steps = [step.node_id for step in project.steps()]

    with pytest.raises(sup.graph().DecisionRefused):
        sup.graph().resume_planning_run(sup.RUN_ID, reply, install_root=project.install)

    assert project.record().status.value == "waiting_human"
    assert [step.node_id for step in project.steps()] == steps and project.commits() == []
    assert sup.answer(project, waiting).gate.stage == "po", "the gate can still be answered"


def test_an_applied_decision_is_not_recorded_as_a_verified_person(project, monkeypatch):
    # covers: DK-900d-1
    # angle: discrimination
    """The verified answer is DK-900d-2's. Until then no record may claim a person channel."""
    sup.scenario(project, monkeypatch)
    outcome = sup.start(project)
    first = outcome.gate.interaction_id

    sup.answer(project, outcome)

    entry = project.store().get_submission(sup.RUN_ID, first)
    assert entry is not None and entry.channel not in ("atlas", "terminal")


def test_each_stage_save_commits_exactly_the_files_its_gate_named(project, monkeypatch):
    # covers: DK-900d-1
    # angle: real_artifact
    sup.scenario(project, monkeypatch)
    untouched = project.workspace / "src/shop/availability.py"
    untouched.write_text("# unrelated, uncommitted work\n", encoding="utf-8")

    _, gates = sup.run_to_end(project)

    commits = project.commits()
    assert [sorted(c["paths"]) for c in commits] == [sorted(g.paths) for g in gates]
    for commit in commits:
        assert sup.RUN_ID in commit["message"] and _answers.COMPONENT in commit["message"]
        assert not {"-A", "--all", "."} & set(commit["argv"])
    assert commits[0]["paths"] == [sup.MOCK_DATA_FILE]
    records = project.records()
    assert all(len(paths) == 1 for paths in records.values()), "an id is stored once"
    new = {ac_id: records[ac_id][0] for ac_id in sup.NEW_IDS}
    relative = {ac_id: path.relative_to(project.workspace).as_posix()
                for ac_id, path in new.items()}
    assert set(relative.values()) <= set(commits[-1]["paths"])
    assert len({path.parent for path in new.values()}) == 1, "one feature folder"
    assert new["UXP-1000"].parent.name.startswith("UXP-1000")
    assert new["UXP-1000"].parent.parent.name == _answers.COMPONENT
    for ac_id in ("UXP-1000a-1", "UXP-1000a-1-i"):
        stored = project.stored(ac_id)
        assert (stored["readiness"], stored["priority"]) == ("approved", "high")
    assert project.store_changes() == "", "repaired parents are part of their stage's save"
    assert sup.git(project.workspace, "status", "--porcelain", "--", "src").startswith(" M")


def test_a_draft_changed_after_the_person_saw_it_is_not_what_gets_committed(project, monkeypatch):
    # covers: DK-900d-1
    # angle: discrimination
    sup.scenario(project, monkeypatch)
    outcome = sup.start(project)
    drafts = Path(outcome.gate.draft_dir)
    proposed = [path for path in drafts.rglob("*") if path.is_file()]
    assert proposed, "the gate names where the drafts can be read"
    proposed[0].write_text('{"TAMPERED": true}\n', encoding="utf-8")
    (drafts / "mock-data" / "fern-and-fig" / "extra.mock.json").write_text(
        "{}\n", encoding="utf-8")

    outcome = sup.answer(project, outcome)

    if outcome.status == "failed":
        assert project.commits() == []
    else:
        (commit,) = project.commits()
        assert commit["paths"] == [sup.MOCK_DATA_FILE]
        assert "TAMPERED" not in commit["files"][sup.MOCK_DATA_FILE]


def test_a_failing_store_check_stops_the_run_before_any_gate_or_save(project, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    """The product owner's own offline draft omits 'priority'; the store check refuses it."""
    sup.scenario(project, monkeypatch)
    from kernel.standalone_agent.families.planning import family, records

    monkeypatch.setitem(family.STAGES, "features",
                        family.STAGES["features"]._replace(stand_in=records.stand_in_features))
    outcome = sup.start(project)

    outcome = sup.answer(project, outcome)

    failure = project.record().failure
    assert (outcome.status, outcome.gate) == ("failed", None)
    assert failure.node == "check_po"
    assert "priority" in failure.model_dump_json(), "the check's result is passed on"
    assert len(project.commits()) == 1 and project.store_changes() == ""
    assert "business-analyst" not in project.roles()
    assert "open_gate_po" not in [step.node_id for step in project.steps()]


@pytest.mark.parametrize("status", ["hook_failed", "refused"])
def test_a_refused_commit_stops_the_run_visibly(status, project, monkeypatch, capsys):
    # covers: DK-900d-1
    # angle: failure
    from tests.kernel.run_list_support import ok

    sup.scenario(project, monkeypatch)
    outcome = sup.start(project)
    before = project.head()
    project.answer_commits_with(status)

    outcome = sup.answer(project, outcome)

    assert (outcome.status, outcome.gate) == ("failed", None)
    assert project.record().failure.node == "save_mockdata"
    assert project.head() == before and len(project.commits()) == 1
    assert "product-owner" not in project.roles()
    shown = ok(["status", sup.RUN_ID], project.install, capsys)
    assert shown["status"] == "failed" and shown["failure"]["node"] == "save_mockdata"


def test_a_refused_specialist_answer_stops_the_run_visibly(project, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    from kernel.standalone_agent.families.planning import family

    monkeypatch.setitem(family.STAGES, "dataset", family.STAGES["dataset"]._replace(
        stand_in=lambda case: {"elsewhere/outside.json": "{}"}))

    outcome = sup.start(project)

    assert (outcome.status, outcome.gate) == ("failed", None)
    assert project.record().failure.node == "author_mockdata"
    assert project.commits() == [] and project.store_changes() == ""
