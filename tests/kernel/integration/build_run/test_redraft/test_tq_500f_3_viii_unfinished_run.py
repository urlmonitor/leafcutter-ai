"""TQ-500f-3-viii: the person and the test writer learn that the run of the new tests was cut."""

from __future__ import annotations

import pytest

from tests.kernel.integration.build_run import _support as sup

pytestmark = pytest.mark.shared_layout_reader

LIMIT_TEXT = "0.2s timeout budget"


@pytest.fixture
def cut_twice(project, monkeypatch) -> sup.Project:
    """A build run whose red check is cut by its time limit twice, so it waits for a person."""
    monkeypatch.setenv("LEAFCUTTER_DONE_PROOF_PYTEST_TIMEOUT_SECONDS", "0.2")
    sup.scenario(project, monkeypatch, tests="red")
    outcome = sup.start(project)
    assert outcome.status == "waiting_human", project.record().failure
    return project


def test_the_question_names_the_time_limit(cut_twice):
    # covers: TQ-500f-3-viii
    # angle: criterion
    gate = cut_twice.outcomes[-1].gate
    question = cut_twice.store().load_interaction(sup.RUN_ID, gate.interaction_id).question

    assert cut_twice.record().failure.code == "test_run_timed_out"
    assert LIMIT_TEXT in question
    assert question.endswith("Retry the gate, redraft the tests or cancel?")


def test_the_next_request_to_the_test_writer_names_the_time_limit(cut_twice):
    # covers: TQ-500f-3-viii
    # angle: criterion
    first, second = cut_twice.calls

    assert LIMIT_TEXT not in first["goal"]
    assert LIMIT_TEXT in second["goal"]
