"""DK-900d-1: the route table and the outcome-to-stages mapping are code, and runs follow them."""

from __future__ import annotations

import pytest

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

AC_STAGES = {"strategic": ("po", "ba", "itpo", "test_design"),
             "behavioral": ("ba", "itpo", "test_design"),
             "technical": ("itpo", "test_design")}
#: (flow, mock data, mockup) to the product-truth stages, in their fixed order.
TRUTH_STAGES = {
    (True, True, True): ("mockdata", "mockup", "flow"),
    (True, False, False): ("flow",),
    (False, True, True): ("mockdata", "mockup"),
    (False, False, True): ("mockup",),
    (False, True, False): ("mockdata",),
    (False, False, False): (),
}


@pytest.mark.parametrize("needs", list(TRUTH_STAGES), ids=str)
@pytest.mark.parametrize("route", list(AC_STAGES))
def test_the_stages_follow_the_route_and_the_classification(route, needs):
    # covers: DK-900d-1
    # angle: boundary
    """A journey without data is 'full-set' too: only its flow is authored, because the other
    two authors refuse a classification that does not call for them. A technical request with a
    new flow also gets the business analyst, as plan-feature.js does."""
    stages = sup.graph().planning_stages(route, _answers.classification(needs))

    expected = AC_STAGES[route]
    if route == "technical" and needs[0]:
        expected = ("ba", *expected)
    assert tuple(stages) == TRUTH_STAGES[needs] + expected


@pytest.mark.parametrize("route", ["covered", "unknown", ""])
def test_a_route_without_stages_is_refused(route):
    # covers: DK-900d-1
    # angle: failure
    with pytest.raises(ValueError):
        sup.graph().planning_stages(route, _answers.classification(_answers.NOTHING))


def test_a_behavioral_request_skips_the_product_owner_and_uses_the_triaged_parent(
        project, monkeypatch):
    # covers: DK-900d-1
    # angle: discrimination
    sup.scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)

    _, gates = sup.run_to_end(project)

    assert project.model_steps() == [
        "triage", "classify", "author_ba", "author_itpo", "author_test_design"]
    assert [gate.stage for gate in gates] == ["ba", "itpo", "test_design"]
    analyst = project.calls[2]
    assert (analyst["role"], analyst["parent"], analyst["flow"]) == (
        "business-analyst", "UXP-920a", sup.FLOW)


def test_a_full_set_runs_the_three_truth_authors_and_hands_the_new_flow_to_the_analyst(
        project, monkeypatch):
    # covers: DK-900d-1
    # angle: seam
    """No flow is supplied: the analyst must get the one the flow author's stage saved."""
    sup.scenario(project, monkeypatch, needs=_answers.FULL_SET)

    _, gates = sup.run_to_end(project, flow=None, nodes=())

    assert [gate.stage for gate in gates] == [
        "mockdata", "mockup", "flow", "po", "ba", "itpo", "test_design"]
    assert len(project.model_steps()) == 9
    flows = [path for commit in project.commits() for path in commit["paths"]
             if path.startswith("docs/product-truth/flows/")]
    (analyst,) = [call for call in project.calls if call["role"] == "business-analyst"]
    assert flows == [f"docs/product-truth/flows/{analyst['flow']}.flow.json"]
    assert analyst["flow"] != sup.FLOW


def test_without_a_flow_the_run_stops_before_the_business_analyst(project, monkeypatch):
    # covers: DK-900d-1
    # angle: failure
    """Mock data alone gives the analyst nothing to decompose; the route picks no flow itself."""
    sup.scenario(project, monkeypatch)

    outcome = sup.start(project, flow=None, nodes=())

    failure = project.record().failure
    assert (outcome.status, outcome.gate) == ("failed", None)
    assert failure.node == "choose_stages" and "flow" in failure.remedy.lower()
    assert "business-analyst" not in project.roles()
    assert "product-owner" not in project.roles(), "no author is paid for a plan that cannot end"
    assert project.commits() == []


def test_a_covered_request_waits_for_the_person_before_anything_else_runs(project, monkeypatch):
    # covers: DK-900d-1
    # angle: criterion
    sup.scenario(project, monkeypatch, route="covered")

    outcome = sup.start(project)

    assert (outcome.status, outcome.gate.gate_id) == ("waiting_human", "gate_covered")
    assert {"force", "cancel"} <= set(outcome.gate.choices)
    assert "approve" not in outcome.gate.choices
    assert project.roles() == ["ac-triage"]

    cancelled = sup.answer(project, outcome, "cancel")

    assert cancelled.status == "cancelled" and project.roles() == ["ac-triage"]
    assert project.commits() == []


def test_forcing_a_covered_request_continues_as_a_strategic_one(project, monkeypatch):
    # covers: DK-900d-1
    # angle: discrimination
    sup.scenario(project, monkeypatch, route="covered")

    outcome = sup.answer(project, sup.start(project), "force")

    assert outcome.gate.stage == "mockdata"
    outcome = sup.answer(project, outcome)
    assert outcome.gate.stage == "po"
    assert project.roles() == [
        "ac-triage", "pt-classifier", "mock-data-author", "product-owner"]
