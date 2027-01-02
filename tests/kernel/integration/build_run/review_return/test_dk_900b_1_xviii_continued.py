"""DK-900b-1-xviii: a run that stops on the way back from the review, or stopped before it existed."""

# criterion: DK-900b-1-xviii
from __future__ import annotations

from typing import Any

import pytest

from tests.kernel.integration.build_run import _support as sup
from tests.kernel.integration.build_run.review_return import _runs as rv

pytestmark = pytest.mark.shared_layout_reader


class Died(Exception):
    """The process ends after a node did its work and before the checkpoint holds it."""


def _dying(patch: pytest.MonkeyPatch, died: list[tuple[str, int]], runs: dict[str, int]) -> None:
    """Each run of each node from the first review on dies once at its end."""
    from kernel.graphs.build_run import graph

    real = graph._bound

    def bound(env: Any, step: Any) -> Any:
        inner, name = real(env, step), step.__name__

        def node(state: Any) -> Any:
            update = inner(state)
            key = (name, runs.get(name, 0))
            if (name == "review" or state.get("review_attempt")) and key not in died:
                died.append(key)
                raise Died(name)
            runs[name] = runs.get(name, 0) + 1
            return update

        return node

    patch.setattr(graph, "_bound", bound)


def _to_its_end(seen: rv.Seen) -> None:
    """Start the run and continue it each time it died."""
    def start() -> Any:
        return sup.start(seen.project)

    def go_on() -> Any:
        return sup.graph().continue_build_run(sup.RUN_ID, install_root=seen.project.install)

    action = start
    for _ in range(80):
        try:
            rv.drive(seen, action)
        except Died:
            action = go_on
        else:
            return
    pytest.fail("the run never stopped dying")


def test_a_run_that_stops_at_any_step_of_a_return_goes_on(install, tmp_path, monkeypatch):
    # covers: DK-900b-1-xviii
    # angle: failure
    died: list[tuple[str, int]] = []
    _dying(monkeypatch, died, {})
    seen = rv.made(install, tmp_path, [
        rv.high(rv.ON_TESTS, rv.ON_CODE), rv.high(rv.ON_CODE), rv.high(rv.ON_CODE), rv.CLEAN])

    _to_its_end(seen)

    assert (seen.outcome.status, seen.outcome.gate.gate_id) == ("waiting_human", rv.GATE)
    assert seen.roles == ["test-writer", "python-coder", "pr-reviewer", "test-writer",
                          "python-coder", "pr-reviewer", "python-coder", "pr-reviewer"]
    passed = {name for name, _ in died}
    assert {"changelog_entry", "stage_knowledge", "prepare_wrong_versions", "wrong_version_check",
            "write_failing_tests", "red_gate", "implement", "green_gate", "review",
            "open_code_gate"} <= passed
    # A step that died is recorded as failed; a passed one is never recorded as done.
    assert {step.outcome for step in seen.project.steps() if step.node_id in (
        "changelog_entry", "stage_knowledge", "prepare_wrong_versions", "wrong_version_check")
        } == {"failed"}


def test_a_run_stopped_by_the_earlier_code_goes_on_with_the_return(install, tmp_path):
    # covers: DK-900b-1-xviii
    # angle: boundary
    """It stopped at a review without a verdict; its checkpoint holds none of the new keys."""
    unread = {"verdict_obtained": False, "message": "no answer", **rv.high(rv.ON_CODE)}
    seen = rv.run(install, tmp_path, [unread, rv.high(rv.ON_CODE), rv.CLEAN])
    assert (seen.outcome.status, seen.project.record().failure.code) == (
        "failed", "review_no_verdict")
    values = sup.graph().read_build_state(sup.RUN_ID, install_root=seen.project.install)
    assert not {"review_findings", "review_returns", "review_way"} & set(values)

    rv.go_on(seen)

    assert seen.outcome.status == "waiting_host", seen.project.record().failure
    assert seen.roles == ["test-writer", "python-coder", "pr-reviewer", "pr-reviewer",
                          "python-coder", "pr-reviewer", "test-breaker"]


def test_the_shape_of_the_route_is_unchanged():
    # covers: DK-900b-1-xviii
    # angle: seam
    """`leafcutter resume` refuses a run whose route changed since it started."""
    from kernel.graphs.routes import ROUTES

    load = ROUTES["build-feature"].load_graph
    assert load is not None
    graph = load()

    assert ("review", "changelog_entry") in graph.edges
    assert "review" not in graph.branches
    leading = {source for source, branches in graph.branches.items()
               for branch in branches.values() if "implement" in (branch.ends or {}).values()}
    assert leading == {"assemble_context", "red_gate", "green_gate", "wrong_version_check",
                       "code_decision"}
