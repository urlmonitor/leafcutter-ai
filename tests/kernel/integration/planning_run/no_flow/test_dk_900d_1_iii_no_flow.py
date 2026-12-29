"""
MODULE: tests.kernel.integration.planning_run.no_flow.test_dk_900d_1_iii_no_flow
GOAL: A planning request that needs no product-truth artifact runs through without a flow.
BUSINESS CONTEXT: DK-900d-1-iii. Two real runs stopped although nothing was missing.
ARCHITECTURE: The real planning graph in a temporary git workspace with the scripted provider.
"""

from __future__ import annotations

import json
import shutil
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from tests.kernel.integration.planning_run import _answers
from tests.kernel.integration.planning_run._support import (
    FLOW, NODES, RUN_ID, advance_to, answer, git, graph, run_to_end, scenario, start,
)

ANALYST = "business-analyst"
PARENT = "UXP-920a"
NEW_L3 = "UXP-920a-1-i"
TRUTH = "docs/product-truth"
AUTHORS = {"business-analyst", "product-owner", "it-po", "test-designer",
           "flow-author", "mock-data-author", "mockup-author"}

pytestmark = pytest.mark.shared_layout_reader


def _analyst_call(project: Any) -> dict[str, Any]:
    (call,) = [call for call in project.calls if call.get("role") == ANALYST]
    return call


def _room(parent: str, held: int, free: int) -> str:
    return (f"{parent} holds {held} of at most 5 L2 children: at most {free} "
            "new entries with an empty under.")


def _assert_every_analyst_call_has_the_room(project: Any, second_holds: str) -> None:
    """Two analyst calls, both told the room; the second also holds ``second_holds``."""
    first, second = [call for call in project.calls if call.get("role") == ANALYST]
    for call in (first, second):
        assert _room(PARENT, 0, 5) in json.dumps(call)
    assert second_holds not in json.dumps(first)
    assert second_holds in json.dumps(second)


def _commit_all(project: Any, message: str) -> None:
    git(project.workspace, "add", "-A")
    git(project.workspace, "commit", "-q", "-m", message)


def _store_l2(project: Any, parent: str, count: int) -> None:
    """Store and commit ``count`` L2 records, none of them done, below ``parent``."""
    (parent_path,) = project.records()[parent]
    for number in range(1, count + 1):
        ac_id = f"{parent}-{number}"
        text = yaml.safe_dump({
            "id": ac_id, "level": "L2", "parent": parent, "title": f"Stored {number}",
            "status": "approved", "priority": "medium"}, sort_keys=False)
        (parent_path.parent / f"{ac_id}.yaml").write_text(text, encoding="utf-8", newline="\n")
    _commit_all(project, "stored L2")


def _flow_document(project: Any, flow: str) -> dict[str, Any]:
    path = project.workspace / TRUTH / "flows" / f"{flow}.flow.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _committed(project: Any) -> set[str]:
    return {path for commit in project.commits() for path in commit["paths"]}


def _assert_stopped(project: Any, outcome: Any, node: str, code: str) -> None:
    """The run failed at ``node`` with ``code`` before any author was paid."""
    failure = project.record().failure
    assert (outcome.status, failure.node, failure.code) == ("failed", node, code), failure
    assert not set(project.roles()) & AUTHORS


def test_a_behavioral_request_without_a_flow_asks_the_analyst_with_the_parent_and_its_room(
        project, monkeypatch):
    # covers: DK-900d-1-iii
    # angle: criterion
    """The analyst is asked with the parent alone and told the room under it."""
    scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)
    outcome = advance_to(project, start(project, flow=None, nodes=()), "ba")
    call = _analyst_call(project)
    assert call["parent"] == PARENT
    assert not {"flow", "nodes", "mock_data"} & set(call)
    assert _room(PARENT, 0, 5) in json.dumps(call)
    assert outcome.gate.stage == "ba"


def test_a_full_feature_takes_requirements_below_its_stored_l2(project, monkeypatch):
    # covers: DK-900d-1-iii
    # angle: boundary
    """A full feature does not stop the run; an L3 below a stored L2 is saved and approved."""
    _store_l2(project, PARENT, 5)
    scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)
    outcome, _ = run_to_end(project, flow=None, nodes=())
    assert outcome.status == "completed"
    assert _room(PARENT, 5, 0) in json.dumps(_analyst_call(project))
    records = project.records()
    assert project.stored(NEW_L3)["readiness"] == "approved"
    assert NEW_L3 in project.stored("UXP-920a-1")["covered_by"]
    for ac_id in (NEW_L3, "UXP-920a-1"):
        assert records[ac_id][0].relative_to(project.workspace).as_posix() in _committed(project)
    l2 = {ac_id for ac_id in records if project.stored(ac_id).get("level") == "L2"
          and project.stored(ac_id).get("parent") == PARENT}
    assert l2 == {f"{PARENT}-{number}" for number in range(1, 6)}, "no L2 beyond the limit"
    assert project.store_changes() == ""


@pytest.mark.parametrize(("limit", "children", "free"), [(7, 2, 5), (5, 6, 0)])
def test_the_room_comes_from_the_tree_limits_and_is_never_negative(
        monkeypatch, tmp_path, limit, children, free):
    # covers: DK-900d-1-iii
    # angle: boundary
    """The limit is the repository's, not a constant; an over-full feature takes no more."""
    from kernel.graphs.planning import preflight
    from kernel.graphs.planning.checks import scripts

    asked: list[list[str]] = []

    def limits(env: Any, root: Any, arguments: list[str], node: str) -> dict[str, int]:
        asked.append(arguments)
        return {"limit": limit, "children": children}

    monkeypatch.setattr(scripts, "tree_limits", limits)
    line = preflight.parent_room(None, {"workspace": str(tmp_path)}, PARENT, "author_ba")
    assert line.startswith(f"{PARENT} holds {children} of at most {limit} L2 children: ")
    assert f"at most {free} new entries" in line
    assert asked == [["--room", PARENT]]


@pytest.mark.parametrize("route", ["strategic", "behavioral"])
def test_strategic_and_behavioral_runs_without_a_flow_reach_their_end(
        project, monkeypatch, route):
    # covers: DK-900d-1-iii
    # angle: reachability
    """Both routes go through every remaining stage to completed, without a flow."""
    scenario(project, monkeypatch, route=route, needs=_answers.NOTHING)
    before = set(project.records())
    outcome, gates = run_to_end(project, flow=None, nodes=())
    assert outcome.status == "completed"
    expected = ["ba", "itpo", "test_design"]
    assert [gate.stage for gate in gates] == (
        ["po", *expected] if route == "strategic" else expected)
    new = set(project.records()) - before
    stored = {ac_id: project.stored(ac_id) for ac_id in new}
    leaves = [ac_id for ac_id, record in stored.items() if record["level"] in ("L2", "L3")]
    assert leaves
    for ac_id in leaves:
        assert (stored[ac_id]["readiness"], stored[ac_id]["priority"]) == ("approved", "high")
    for ac_id, record in stored.items():
        assert not {"product_truth", "flow_ref"} & set(record), ac_id
        (path,) = project.records()[ac_id]
        assert path.relative_to(project.workspace).as_posix() in _committed(project)
    parent = PARENT
    if route == "strategic":
        (parent,) = [ac_id for ac_id, record in stored.items() if record["level"] == "L1"]
    call = _analyst_call(project)
    assert call["parent"] == parent
    assert _room(parent, 0, 5) in json.dumps(call)
    assert project.store_changes() == ""
    assert not [path for path in _committed(project) if path.startswith(TRUTH)]


def test_a_named_flow_still_reaches_the_analyst_with_its_nodes_and_dataset(project, monkeypatch):
    # covers: DK-900d-1-iii
    # angle: discrimination
    """A named flow is handed over although no product-truth stage is planned."""
    scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)
    advance_to(project, start(project), "ba")
    call = _analyst_call(project)
    assert (call["flow"], call["nodes"], call["mock_data"]) == (
        FLOW, list(NODES), _flow_document(project, FLOW)["mock_data_ref"])
    assert "new entries with an empty under" not in json.dumps(call)


def test_a_newly_planned_flow_reaches_the_analyst_with_its_nodes_and_dataset(
        project, monkeypatch):
    # covers: DK-900d-1-iii
    # angle: discrimination
    """The flow the run itself saved is handed over with every node and its dataset."""
    scenario(project, monkeypatch, route="strategic", needs=_answers.FULL_SET)
    advance_to(project, start(project, flow=None, nodes=()), "ba")
    call = _analyst_call(project)
    assert call["flow"] != FLOW
    document = _flow_document(project, call["flow"])
    assert call["nodes"] == [
        item["id"] for item in [*document["steps"], *document.get("branches", [])]]
    assert call["mock_data"] == document["mock_data_ref"]
    assert "new entries with an empty under" not in json.dumps(call)


def test_a_named_flow_that_is_missing_stops_before_an_author(project, monkeypatch):
    # covers: DK-900d-1-iii
    # angle: failure
    """A flow that is not stored stops the run at its start."""
    scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)
    outcome = start(project, flow="fern-and-fig/not-stored", nodes=())
    _assert_stopped(project, outcome, "start_run", "flow_not_found")


def test_a_named_flow_without_a_dataset_stops_before_an_author(project, monkeypatch):
    # covers: DK-900d-1-iii
    # angle: failure
    """A flow that names no dataset stops the run at its start."""
    document = _flow_document(project, FLOW)
    del document["mock_data_ref"]
    path = project.workspace / TRUTH / "flows" / f"{FLOW}.flow.json"
    path.write_text(json.dumps(document), encoding="utf-8", newline="\n")
    _commit_all(project, "flow without dataset")
    scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)
    outcome = start(project, flow=FLOW, nodes=())
    _assert_stopped(project, outcome, "start_run", "flow_without_dataset")


def test_a_named_flow_with_too_many_steps_stops_before_an_author(project, monkeypatch):
    # covers: DK-900d-1-iii
    # angle: failure
    """A flow with more steps than the room under the parent stops the run."""
    _store_l2(project, PARENT, 5)
    scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)
    outcome = start(project, flow=FLOW, nodes=())
    _assert_stopped(project, outcome, "choose_stages", "tree_limit_exceeded")


@pytest.mark.parametrize("needs", [(False, True, False), (False, False, True),
                                   (False, True, True)])
def test_mock_data_or_mockup_without_a_flow_still_stops(project, monkeypatch, needs):
    # covers: DK-900d-1-iii
    # angle: discrimination
    """Mock data or a mockup without a flow still stops at the choice of stages."""
    scenario(project, monkeypatch, route="behavioral", needs=needs)
    head = project.head()
    outcome = start(project, flow=None, nodes=())
    _assert_stopped(project, outcome, "choose_stages", "analyst_needs_a_flow")
    assert (project.commits(), project.head()) == ([], head)


def test_a_project_without_a_product_truth_store_needs_no_flow(project, monkeypatch):
    # covers: DK-900d-1-iii
    # angle: boundary
    """The chosen stages decide, not the classification: left-out stages stop nothing."""
    shutil.rmtree(project.workspace / TRUTH)
    _commit_all(project, "no product-truth store")
    scenario(project, monkeypatch, route="behavioral", needs=_answers.MOCK_DATA_ONLY)
    from kernel.standalone_agent.families.planning import family

    def classify(case: Any) -> dict[str, Any]:
        # Without a store there is no dataset to extend.
        found = _answers.classification(_answers.MOCK_DATA_ONLY, case.facts["request"])
        return {**found, "decision": "create", "extends": None}

    monkeypatch.setitem(family.STAGES, "classify",
                        family.STAGES["classify"]._replace(stand_in=classify))
    outcome = start(project, flow=None, nodes=())
    assert outcome.status == "waiting_human", project.record().failure
    assert outcome.gate.stage == "ba"
    assert not {"flow", "nodes", "mock_data"} & set(_analyst_call(project))


def test_a_run_stopped_by_the_old_rule_continues_without_paying_again(project, monkeypatch):
    # covers: DK-900d-1-iii
    # angle: discrimination
    """A run stopped at choose_stages by the old rule continues; triage and classify are kept."""
    from kernel.graphs.planning import preflight, start_steps

    scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)

    def always_stop(env: Any, state: Any, stages: Any) -> None:
        raise preflight.stop("choose_stages", "analyst_needs_a_flow", "stopped by the old rule")

    with monkeypatch.context() as patch:
        patch.setattr(start_steps, "_check_analyst", always_stop)
        stopped = start(project, flow=None, nodes=())
    _assert_stopped(project, stopped, "choose_stages", "analyst_needs_a_flow")
    outcome = graph().continue_planning_run(RUN_ID, install_root=project.install)
    assert outcome.status == "waiting_human", project.record().failure
    assert outcome.gate.stage == "ba"
    assert project.roles().count("ac-triage") == 1
    assert project.roles().count("pt-classifier") == 1
    assert answer(project, outcome).gate.stage == "itpo"


def test_a_planned_flow_that_saved_no_flow_stops_before_the_analyst(monkeypatch):
    # covers: DK-900d-1-iii
    # angle: failure
    """A full run cannot reach this: a flow stage that saved no flow is still a stop."""
    from kernel.graphs.planning import author_steps, models, preflight
    from kernel.graphs.planning.request import StageStop
    from kernel.persistence.memory import MemoryRunStore

    paid: list[Any] = []
    monkeypatch.setattr(models, "run", lambda *args: paid.append(args))
    monkeypatch.setattr(preflight, "parent_room", lambda *args: "room")
    env: Any = SimpleNamespace(store=MemoryRunStore(), run_id=RUN_ID)
    state: Any = {"route": "behavioral", "triage_parent": PARENT, "flow": None,
                  "stages": ["flow", "ba"], "saved_artifacts": []}
    with pytest.raises(StageStop) as stopped:
        author_steps.author(env, state, "ba")
    assert (stopped.value.node, stopped.value.code) == ("author_ba", "analyst_needs_a_flow")
    assert paid == []


def test_a_recorded_analyst_step_is_taken_again_after_a_crash(project, monkeypatch):
    # covers: DK-900d-1-iii
    # angle: failure
    """The process dies after the analyst was paid; continuing reuses the recorded answer."""
    from kernel.graphs.planning import models

    scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)
    real = models.run

    def dies_after_the_analyst(env: Any, state: Any, node: str, *args: Any) -> Any:
        output = real(env, state, node, *args)
        if node == "author_ba":
            raise RuntimeError("the process died")
        return output

    with monkeypatch.context() as patch:
        patch.setattr(models, "run", dies_after_the_analyst)
        with pytest.raises(RuntimeError):
            start(project, flow=None, nodes=())
    outcome = graph().continue_planning_run(RUN_ID, install_root=project.install)
    assert outcome.status == "waiting_human", project.record().failure
    assert outcome.gate.stage == "ba"
    assert project.roles().count(ANALYST) == 1


def test_an_edit_at_the_analyst_gate_is_told_the_room_again(project, monkeypatch):
    # covers: DK-900d-1-iii
    # angle: boundary
    """The redraft the person asks for still knows the room under the feature."""
    scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)
    waiting = advance_to(project, start(project, flow=None, nodes=()), "ba")
    feedback = "Say when the shopper is told."
    outcome = graph().resume_planning_run(
        RUN_ID, {"gate_id": waiting.gate.gate_id, "action": "edit", "feedback": feedback},
        install_root=project.install)
    assert outcome.status == "waiting_human", project.record().failure
    assert outcome.gate.stage == "ba"
    _assert_every_analyst_call_has_the_room(project, feedback)


def test_a_repeat_after_a_refused_draft_is_told_the_room_again(project, monkeypatch):
    # covers: DK-900d-1-iii
    # angle: boundary
    """The attempt after a failed check still knows the room under the feature."""
    from kernel.graphs.planning.checks import scripts

    scenario(project, monkeypatch, route="behavioral", needs=_answers.NOTHING)
    finding = "RECORDED-CHECK-FINDING"

    def refused(env: Any, root: Any, ids: Any, node: str) -> None:
        raise scripts.failed(node, "tree_limit_exceeded", finding, "")

    with monkeypatch.context() as patch:
        patch.setattr(scripts, "check_limits", refused)
        stopped = start(project, flow=None, nodes=())
    assert (stopped.status, project.record().failure.node) == ("failed", "check_ba")
    outcome = graph().continue_planning_run(RUN_ID, install_root=project.install)
    assert outcome.status == "waiting_human", project.record().failure
    assert outcome.gate.stage == "ba"
    _assert_every_analyst_call_has_the_room(project, finding)


# DECISION HISTORY
# ================================================================================
# - 2026-12-29 10:00 [python-coder]: Tests of planning without a flow. (#DK-900d-1-iii)
# - 2026-12-29 11:00 [python-coder]: Guards for the second stop, a rerun and a redraft. (#DK-900d-1-iii)
