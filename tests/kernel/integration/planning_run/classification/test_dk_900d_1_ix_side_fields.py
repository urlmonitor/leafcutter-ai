"""DK-900d-1-ix: the add-or-extend fields count only when an artifact is to be drafted.

``decision`` and ``extends`` say whether a stored artifact is extended. With the outcome 'none'
nothing is drafted, so the classifier may fill them any way the output schema allows.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from kernel.standalone_agent.errors import OutputRejectedError
from kernel.standalone_agent.families.planning import decisions, family
from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

#: (flow, mock data, mockup) of every outcome under which something is drafted.
DRAFTING = [(True, True, True), (False, True, True), (False, False, True), (False, True, False)]
#: (decision, extends, what a drafting run is told about them)
BAD_SIDE_FIELDS = (
    ("extend", None, "The extended artifact is not registered: None"),
    ("extend", "fern-and-fig/no-such-thing",
     "The extended artifact is not registered: fern-and-fig/no-such-thing"),
    ("create", _answers.CATALOG, "A 'create' decision extends nothing"),
)


def _check(install: Any, answer: dict[str, Any]) -> None:
    """The classifier's check over one small, made-up store."""
    facts = {"components": [_answers.COMPONENT], "entities": ["Plant"],
             "artifacts": [_answers.CATALOG], "request": _answers.REQUEST,
             "install_root": install}
    decisions.check_classify(SimpleNamespace(detail=SimpleNamespace(facts=facts)), answer)


def _answered(needs: tuple[bool, bool, bool], **changed: Any) -> dict[str, Any]:
    return {**_answers.classification(needs), **changed}


def test_a_run_goes_past_a_classification_that_drafts_nothing_and_extends_nothing_named(
        project, monkeypatch):
    # covers: DK-900d-1-ix
    # angle: reachability
    sup.scenario(project, monkeypatch, needs=_answers.NOTHING)
    stage = family.STAGES["classify"]
    monkeypatch.setitem(family.STAGES, "classify", stage._replace(
        stand_in=lambda case: {**stage.stand_in(case), "decision": "extend", "extends": None}))

    outcome = sup.start(project)

    assert outcome.status == "waiting_human", project.record().failure
    assert outcome.gate.stage == "po"
    assert project.model_steps() == ["triage", "classify", "author_po"]


@pytest.mark.parametrize(("decision", "extends"), [case[:2] for case in BAD_SIDE_FIELDS], ids=str)
def test_the_side_fields_are_not_judged_when_nothing_is_drafted(install, decision, extends):
    # covers: DK-900d-1-ix
    # angle: criterion
    _check(install, _answered(_answers.NOTHING, decision=decision, extends=extends))


@pytest.mark.parametrize(("decision", "extends", "said"), BAD_SIDE_FIELDS, ids=str)
@pytest.mark.parametrize("needs", DRAFTING, ids=str)
def test_the_side_fields_are_judged_when_something_is_drafted(
        install, needs, decision, extends, said):
    # covers: DK-900d-1-ix
    # angle: discrimination
    with pytest.raises(OutputRejectedError) as refused:
        _check(install, _answered(needs, decision=decision, extends=extends))

    assert str(refused.value) == said


@pytest.mark.parametrize(("changed", "said"), [
    ({"request": "Something else."}, "restates another request"),
    ({"component": "no-such-component"}, "Unknown component"),
    ({"entities": ["Gnome"]}, "Entities not in the registry"),
    ({"outcome": "full-set"}, "does not follow from the needs"),
    ({"dispatch": ["flow-author"]}, "dispatch list does not match"),
], ids=["request", "component", "entities", "outcome", "dispatch"])
@pytest.mark.parametrize("needs", [_answers.NOTHING, _answers.MOCK_DATA_ONLY], ids=str)
def test_the_other_checks_of_the_answer_stay(install, needs, changed, said):
    # covers: DK-900d-1-ix
    # angle: failure
    if needs != _answers.NOTHING and "outcome" in changed:
        changed = {"outcome": "none"}
    with pytest.raises(OutputRejectedError, match=said):
        _check(install, _answered(needs, decision="extend", extends=None, **changed))
