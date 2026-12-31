"""
MODULE: kernel.graphs.planning.assignments
GOAL: The assignment fields of each authoring role, taken from the run's state and the files its
    earlier stages saved.
BUSINESS CONTEXT: DK-900d-1. An author starts from the request, the classification and the saved
    artifacts; what a role cannot take stops the run before the model is called.
ARCHITECTURE: One function per role. It only writes the input files a role takes by path
    (classification, pre-pass report) into the run's draft folder.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from kernel.graphs.planning import preflight, routing, workspace
from kernel.graphs.planning.state import PlanningState, RunEnv

_FLOWS = f"{workspace.TRUTH_ROOT}/flows/"
_DATASETS = f"{workspace.TRUTH_ROOT}/mock-data/"
_MOCKUPS = f"{workspace.TRUTH_ROOT}/mockups/"
_LEAVES = ("L2", "L3")


def saved(state: PlanningState, folder: str, suffix: str) -> list[str]:
    """Return the ids of the product-truth artifacts of one kind the run has saved."""
    return [path[len(folder):-len(suffix)] for path in state.get("saved_artifacts", [])
            if path.startswith(folder) and path.endswith(suffix)]


def _input_file(env: RunEnv, state: PlanningState, name: str, content: Any) -> str:
    """Write a JSON input into the draft folder and return its workspace-relative path."""
    path = env.drafts(state) / name
    workspace.write_text(path, json.dumps(content, indent=2))
    return path.relative_to(state["workspace"]).as_posix()


def _truth(env: RunEnv, state: PlanningState, stage: str) -> dict[str, Any]:
    """The classification and what earlier stages saved that the role may take."""
    inputs: dict[str, Any] = {
        "request": state["request"],
        "classification": _input_file(env, state, "classification.json", state["classification"])}
    datasets = saved(state, _DATASETS, ".mock.json")
    if stage != "mockdata" and datasets:
        inputs["mock_data"] = datasets[0]
    mockups = saved(state, _MOCKUPS, ".mockup.json")
    if stage == "flow" and mockups:
        inputs["mockups"] = mockups
    return inputs


def _parent(state: PlanningState, node: str) -> str:
    """The one L1 the business analyst decomposes; it takes exactly one."""
    if state["route"] == "behavioral" and state.get("triage_parent"):
        return str(state["triage_parent"])
    named = (state["stage_ids"].get("po", []) if "po" in state["stages"]
             else state.get("existing_acs", []))
    features = [ac_id for ac_id in named if preflight.record(state, ac_id).get("level") == "L1"]
    if len(features) != 1:
        found = ", ".join(features) or "none"
        raise preflight.stop(node, "analyst_takes_one_parent", (
            f"the business analyst takes exactly one L1 per run; this run has: {found}. "
            "Plan one feature per run."))
    return features[0]


def _analyst(env: RunEnv, state: PlanningState, node: str) -> dict[str, Any]:
    """Parent, flow, nodes and the flow's dataset; the parent alone without a flow."""
    produced = saved(state, _FLOWS, ".flow.json")
    flow = produced[0] if produced else state.get("flow")
    if not flow:
        if preflight.authors_truth(state["stages"]):
            raise preflight.stop(node, "analyst_needs_a_flow", (
                "the business analyst decomposes a product-truth flow and this run has none: "
                "name a stored flow in the request, or plan a request that needs a new one"))
        return {"parent": _parent(state, node)}
    parent = _parent(state, node)
    selected = list(state.get("nodes") or []) if flow == state.get("flow") else []
    nodes = preflight.check_flow(env, state, node, str(flow), selected, parent)
    mock_data = preflight.flow_document(state, str(flow), node)["mock_data_ref"]
    return {"parent": parent, "flow": flow, "nodes": nodes, "mock_data": mock_data}


def handed_ids(state: PlanningState, stage: str) -> list[str]:
    """Return the records the IT PO or the test designer is handed."""
    if stage == "test_design":
        return list(state["stage_ids"].get("itpo", []))
    if "ba" in state["stages"]:
        return list(state["stage_ids"].get("ba", []))
    return [ac_id for ac_id in state.get("existing_acs", [])
            if preflight.record(state, ac_id).get("level") in _LEAVES]


def _handoff(state: PlanningState, stage: str, node: str) -> dict[str, Any]:
    """The stored records of the previous stage, by id and content digest."""
    ids = handed_ids(state, stage)
    if not ids:
        raise preflight.stop(node, "nothing_to_hand_over", (
            "no leaf requirement to hand over: a technical request is enriched on existing "
            "L2/L3 records, and triage named none"))
    records = []
    for ac_id in ids:
        path = workspace.find_record(Path(state["workspace"]), ac_id)
        text = None if path is None else workspace.read_text(path)
        records.append({"id": ac_id, "sha256": f"sha256:{workspace.digest(text)}"})
    source = "it-po" if stage == "test_design" else "business-analyst"
    return {"from_role": source, "records": records}


def inputs(env: RunEnv, state: PlanningState, stage: str) -> dict[str, Any]:
    """Return the assignment fields of one stage's author.

    Raises:
        StageStop: If the run has nothing the role can take.
    """
    node = f"author_{stage}"
    if routing.STAGES[stage].truth_need:
        return _truth(env, state, stage)
    if stage == "po":
        return {"request": state["request"], "component": state["component"]}
    if stage == "ba":
        return _analyst(env, state, node)
    if stage == "itpo":
        return {"handoff": _handoff(state, stage, node)}
    return {"handoff": _handoff(state, stage, node), "pre_pass_report": state["pre_pass"]}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-29 [python-coder]: The analyst takes the parent alone when no flow is planned. (#DK-900d-1-iii)
# - 2026-12-25 [python-coder]: One assignment per authoring role. The analyst takes one parent;
#   several new L1s stop the run. (#DK-900d-1)
# ====================================================================
