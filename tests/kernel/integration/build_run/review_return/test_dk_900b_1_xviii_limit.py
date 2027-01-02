"""DK-900b-1-xviii: two returns a run, then a person is asked with the findings."""

# criterion: DK-900b-1-xviii
from __future__ import annotations

import pytest

from tests.kernel.integration.build_run import _answers
from tests.kernel.integration.build_run.review_return import _runs as rv

pytestmark = pytest.mark.shared_layout_reader


def _numbered(finding: str, number: int) -> str:
    return f"{finding} no. {number}"


def _every_review(*findings: str) -> list[dict]:
    return [rv.high(*(_numbered(item, n) for item in findings)) for n in range(1, 9)]


def test_after_two_returns_a_person_is_asked_with_the_findings(install, tmp_path):
    # covers: DK-900b-1-xviii
    # angle: boundary
    seen = rv.run(install, tmp_path, _every_review(rv.ON_TESTS, rv.ON_CODE))

    assert seen.outcome.status == "waiting_human", seen.project.record().failure
    gate = seen.outcome.gate
    assert (gate.gate_id, sorted(gate.choices)) == (rv.GATE, ["cancel", "redraft", "retry"])
    assert [seen.roles.count(role) for role in _answers.ROLES] == [3, 3, 3, 0]
    question = seen.question()
    for finding in (rv.ON_TESTS, rv.ON_CODE):
        assert _numbered(finding, 3) in question
        assert _numbered(finding, 2) not in question
    assert seen.project.requirement()["work_status"] == "in_progress"
    assert seen.project.step_calls() == [] and "commit" not in seen.steps()


def test_retry_reviews_the_same_files_and_redraft_sends_the_findings_back(install, tmp_path):
    # covers: DK-900b-1-xviii
    # angle: criterion
    seen = rv.run(install, tmp_path, [*_every_review(rv.ON_TESTS, rv.ON_CODE)[:4], rv.CLEAN])
    asked = seen.outcome.gate.interaction_id
    files = (seen.text(rv.SOURCE), seen.text(rv.TEST))
    paid = len(seen.roles)

    rv.answer(seen, "retry")

    assert (seen.outcome.status, seen.outcome.gate.gate_id) == ("waiting_human", rv.GATE)
    assert seen.roles[paid:] == ["pr-reviewer"]
    assert (seen.text(rv.SOURCE), seen.text(rv.TEST)) == files
    assert seen.outcome.gate.interaction_id != asked
    assert _numbered(rv.ON_CODE, 4) in seen.question()

    rv.answer(seen, "redraft")

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    assert seen.roles[paid + 1:] == ["test-writer", "python-coder", "pr-reviewer", "test-breaker"]
    assert _numbered(rv.ON_TESTS, 4) in seen.told("test-writer")[-1]
    assert _numbered(rv.ON_CODE, 4) in seen.told("python-coder")[-1]


def test_cancel_at_the_review_question_takes_everything_back(install, tmp_path):
    # covers: DK-900b-1-xviii
    # angle: failure
    seen = rv.made(install, tmp_path, _every_review(rv.ON_CODE))
    record = (seen.project.workspace / _answers.RECORD_PATH).read_bytes()
    rv.drive(seen, lambda: rv.sup.start(seen.project))
    assert seen.outcome.gate.gate_id == rv.GATE

    assert rv.answer(seen, "cancel").status == "cancelled"

    assert (seen.project.workspace / _answers.RECORD_PATH).read_bytes() == record
    assert seen.text(rv.SOURCE) == _answers.BEFORE
    assert not (seen.project.workspace / rv.TEST).exists()
