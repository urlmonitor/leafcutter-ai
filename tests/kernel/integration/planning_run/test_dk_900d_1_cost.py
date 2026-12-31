"""DK-900d-1: seven steps call a model; routing, checks, gates and stage saves cost zero."""

from __future__ import annotations

import pytest

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

ROLES = ["ac-triage", "pt-classifier", "mock-data-author", "product-owner", "business-analyst",
         "it-po", "test-designer"]
FIELDS = ("input_tokens", "output_tokens", "cache_write_tokens", "cache_read_tokens", "calls")
#: The code and gate steps of the mock-data-only strategic run, in order. Further code steps
#: between them are allowed.
ROUTINE = ["start_run", "route", "choose_stages"] + [
    f"{prefix}_{stage}" for stage in sup.STAGES
    for prefix in ("check", "open_gate", "gate", "save")]
ROUTINE.insert(ROUTINE.index("check_test_design"), "design_prepass")
ROUTINE.insert(ROUTINE.index("save_test_design"), "approve_acs")


def finished(project, monkeypatch):
    sup.scenario(project, monkeypatch)
    return sup.run_to_end(project)


def test_exactly_seven_steps_call_a_model_each_with_one_usage_record(project, monkeypatch):
    # covers: DK-900d-1
    # angle: criterion
    _, gates = finished(project, monkeypatch)

    models = [step for step in project.steps() if step.model_called]
    assert [step.node_id for step in models] == sup.MODEL_STEPS
    assert [step.node_kind for step in models] == ["model"] * 7
    assert [len(step.usage) for step in models] == [1] * 7
    assert [step.usage[0].input_tokens for step in models] == [
        used["input_tokens"] for used in project.usage]
    assert project.roles() == ROLES, "one specialist invocation per model step and no other"
    assert [gate.stage for gate in gates] == list(sup.STAGES)


def test_routing_check_gate_and_save_steps_call_no_model_and_start_with_zero_context(
        project, monkeypatch):
    # covers: DK-900d-1
    # angle: criterion
    finished(project, monkeypatch)

    steps = project.steps()
    routine = [step for step in steps if not step.model_called]
    for step in routine:
        assert step.node_kind in ("code", "gate"), step
        assert (step.context_tokens, step.usage) == (0, []), step
    ids = [step.node_id for step in routine]
    assert [i for i in ids if i in ROUTINE] == ROUTINE, "each routine step is recorded once, in order"
    kinds = {step.node_id: step.node_kind for step in steps}
    for stage in sup.STAGES:
        assert kinds[f"open_gate_{stage}"] == kinds[f"gate_{stage}"] == "gate"
        assert kinds[f"check_{stage}"] == kinds[f"save_{stage}"] == "code"
    order = [step.node_id for step in steps]
    for stage in sup.STAGES:
        first = order.index(f"author_{stage}")
        assert first < order.index(f"check_{stage}") < order.index(f"open_gate_{stage}")


def test_run_total_equals_the_sum_of_the_seven_usage_records(project, monkeypatch):
    # covers: DK-900d-1
    # angle: criterion
    """Every call reports different numbers, so a missed or doubled record changes the total."""
    outcome, _ = finished(project, monkeypatch)
    from kernel.graphs.runtime import run_usage

    expected = {name: sum(used[name] for used in project.usage) for name in FIELDS}
    assert len(project.usage) == 7 and expected["input_tokens"] == 28049
    recorded = run_usage(project.store(), sup.RUN_ID)
    assert {name: recorded[name] for name in FIELDS} == expected
    assert {name: outcome.usage_total[name] for name in FIELDS} == expected


def test_each_model_step_starts_from_recorded_state_keys_only(project, monkeypatch):
    # covers: DK-900d-1
    # angle: criterion
    finished(project, monkeypatch)

    models = {step.node_id: step for step in project.steps() if step.model_called}
    for name in ("triage", "classify"):
        keys = set(models[name].state_keys_read)
        assert "request" in keys, name
        assert keys <= {"request", "ac_index", "product_truth_index"}, (name, keys)
    authors = sup.MODEL_STEPS[2:]
    for name in authors:
        keys = set(models[name].state_keys_read)
        assert {"request", "classification"} <= keys, (name, keys)
        found = {"file_proposals"} if name == "author_itpo" else set()  # by code (DK-900d-1-vii)
        assert keys <= {"request", "classification", "saved_artifacts", *found}, (name, keys)
    for name in authors[1:]:
        assert "saved_artifacts" in models[name].state_keys_read, name
    for name, sent in zip(sup.MODEL_STEPS, project.calls, strict=True):
        assert _answers.REQUEST in sent["goal"], name
        assert _answers.TRIAGE_MARK not in sent["goal"], f"{name} was sent an earlier step's words"
    assert [models[name].context_tokens for name in sup.MODEL_STEPS] == [
        used["input_tokens"] for used in project.usage]


def test_a_step_over_its_allowance_stops_the_run_before_the_model_is_called(project, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    sup.scenario(project, monkeypatch)
    project.allow(author_po=1)

    outcome = sup.start(project)
    outcome = sup.answer(project, outcome)

    failure = project.record().failure
    assert outcome.status == "failed" and outcome.gate is None
    assert (failure.node, failure.code) == ("author_po", "context_allowance_exceeded")
    assert project.roles() == ["ac-triage", "pt-classifier", "mock-data-author"]
    assert len(project.commits()) == 1
