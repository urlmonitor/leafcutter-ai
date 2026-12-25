"""DK-900f-1: the route's resume entry, and the runs this command must not take or damage."""

from __future__ import annotations

import dataclasses

import pytest

from kernel.contracts.enums import RunStatus
from kernel.graphs.routes import ROUTES, Route
from tests.kernel.integration.run_answer import _driver
from tests.kernel.integration.run_answer import _support as sup
from tests.kernel.run_list_support import snapshot

DECISION_RUN = "run-7c7d6474612b438b"
DECISION_QID = "question-0000000000007c7d"


def test_route_declares_its_resume_entry_and_both_installed_routes_do():
    # covers: DK-900f-1
    # angle: seam
    fields = {field.name: field for field in dataclasses.fields(Route)}
    assert "load_answer" in fields, "a route cannot say how its run is continued"
    assert fields["load_answer"].default is None
    for name in ("plan-feature", "build-feature"):
        assert callable(getattr(ROUTES[name], "load_answer", None)), name


@pytest.mark.parametrize("route", ["mute-route", "no-such-route", None])
def test_run_whose_route_cannot_continue_it_keeps_its_answer_slot(project, route):
    # covers: DK-900f-1
    # angle: failure
    """Recording first and failing afterwards would spend the one answer the run can get."""
    project.seed(route=route)
    project.submit("atlas").refused("route_unavailable")
    project.assert_still_waiting()


def test_route_can_refuse_an_answer_before_it_is_recorded(project):
    # covers: DK-900f-1
    # angle: failure
    project.seed()
    response = {"free_text": _driver.REFUSE_WORDS}

    reason = project.submit("atlas", response=response).refused("answer_refused")

    assert _driver.REFUSAL_TEXT in reason["text"]
    project.assert_still_waiting()


def test_answer_for_a_run_that_does_not_exist_is_refused_and_creates_nothing(project):
    # covers: DK-900f-1
    # angle: boundary
    project.seed()
    project.submit("atlas", run_id="gr-plan-9999").refused("run_not_found")
    assert sorted(p.name for p in (project.log_root / "runs").iterdir()) == [sup.RUN]


@pytest.mark.parametrize("run_kind", ["decision"])
def test_decision_run_is_listed_as_not_answerable_here(project, run_kind):
    # covers: DK-900f-1
    # angle: boundary
    project.seed(DECISION_RUN, DECISION_QID, run_kind=run_kind, route=None)

    answered, person = project.answer(DECISION_RUN, sup.ANSWER)

    answered.refused("run_not_answerable_here")
    assert sup.QUESTION in person.shown
    project.assert_still_waiting(DECISION_RUN, DECISION_QID)


@pytest.mark.parametrize("act", ["submit", "submit-unproven", "cancel", "cancel-unproven"])
def test_no_way_in_damages_a_waiting_decision_run(project, act):
    # covers: DK-900f-1
    # angle: failure
    """The kernel owns its own runs; DK-1000c-1 and -3 bring them to this command."""
    project.seed(DECISION_RUN, DECISION_QID, run_kind="decision", route=None,
                 status=RunStatus.WAITING_HUMAN)
    before = snapshot(project.run_dir(DECISION_RUN))
    target = {"run_id": DECISION_RUN, "interaction_id": DECISION_QID}
    calls = {
        "submit": lambda: project.submit("atlas", **target),
        "submit-unproven": lambda: project.submit(**target),
        "cancel": lambda: project.cancel("atlas", DECISION_RUN),
        "cancel-unproven": lambda: project.cancel(run_id=DECISION_RUN),
    }

    calls[act]().refused("run_not_answerable_here")

    assert snapshot(project.run_dir(DECISION_RUN)) == before
