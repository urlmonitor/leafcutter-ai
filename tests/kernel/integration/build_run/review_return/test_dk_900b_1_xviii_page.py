"""DK-900b-1-xviii: in a page run the findings go back to the page's author."""

# criterion: DK-900b-1-xviii
from __future__ import annotations

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.producers import _page_support as pages
from tests.kernel.integration.build_run.review_return import _runs as rv

pytestmark = pytest.mark.shared_layout_reader

FINDING = f"{pages.PAGE}:14 the page names a button the shop does not have{rv.TAIL}"
SECOND = pages.GOOD + "\nThe badge is beside the plant.\n"


def _verdicts(patch: pytest.MonkeyPatch, *verdicts: dict) -> list[str]:
    """Set the verdict of each review; return the changes the reviews saw."""
    from kernel.standalone_agent import graph_node

    real, seen = graph_node.run_assignment, []

    def assigned(assignment, **parameters):
        invocation, result = real(assignment, **parameters)
        if assignment["role"] == "pr-reviewer":
            seen.append(assignment["goal"])
            result = result.model_copy(update={"output_payload": {
                **result.output_payload, **verdicts[min(len(seen), len(verdicts)) - 1]}})
        return invocation, result

    patch.setattr(graph_node, "run_assignment", assigned)
    return seen


def _answer(project: sup.Project, action: str):
    return sup.graph().resume_build_run(
        sup.RUN_ID, {"gate_id": rv.GATE, "action": action}, install_root=project.install)


def test_a_page_goes_back_to_its_author(install, tmp_path, monkeypatch):
    # covers: DK-900b-1-xviii
    # angle: seam
    project = pages.make_page_project(install, tmp_path)
    author = pages.answer_with(project, monkeypatch, {pages.PAGE: pages.GOOD},
                               {pages.PAGE: SECOND})
    reviews = _verdicts(monkeypatch, rv.high(FINDING), rv.CLEAN)

    outcome = sup.start(project)

    assert outcome.status == "waiting_host", pages.failure(project)
    assert author.roles == ["build.propose-how-to"] * 2 and len(reviews) == 2
    assert FINDING in [call for call in project.calls if call["role"] == "how-to-author"][1]["goal"]
    assert (project.workspace / pages.PAGE).read_text(encoding="utf-8") == SECOND
    assert not pages.NO_TEST_STEPS & set(project.nodes())
    assert sup.git(project.workspace, "status", "--porcelain") == ""


def test_after_two_returns_of_a_page_a_person_is_asked(install, tmp_path, monkeypatch):
    # covers: DK-900b-1-xviii
    # angle: boundary
    project = pages.make_page_project(install, tmp_path)
    author = pages.answer_with(project, monkeypatch)
    reviews = _verdicts(monkeypatch, *[rv.high(FINDING)] * 5, rv.CLEAN)

    waiting = sup.start(project)

    assert (waiting.status, waiting.gate.gate_id) == ("waiting_human", rv.GATE)
    assert (len(author.roles), len(reviews)) == (3, 3)
    packet = project.store().load_interaction(sup.RUN_ID, waiting.gate.interaction_id)
    assert FINDING in packet.question

    assert _answer(project, "retry").gate.gate_id == rv.GATE
    assert (len(author.roles), len(reviews)) == (3, 4)
    assert _answer(project, "redraft").gate.gate_id == rv.GATE
    assert (len(author.roles), len(reviews)) == (4, 5)
    assert _answer(project, "retry").status == "waiting_host", pages.failure(project)
