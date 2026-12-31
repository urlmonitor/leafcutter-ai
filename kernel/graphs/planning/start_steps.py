"""
MODULE: kernel.graphs.planning.start_steps
GOAL: The steps before authoring: start the run, triage the request, route it, classify it and
    choose the stages.
BUSINESS CONTEXT: DK-900d-1. Triage and classification judge a free text and are model steps;
    the route table and the outcome-to-stages mapping are code.
ARCHITECTURE: Each function takes (env, state) and returns a state update. A model step sees the
    request and compact projections of the two store indexes; only the typed result of triage is
    kept, never its words.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import yaml

from kernel.graphs import runtime
from kernel.graphs.model_step import load_step_settings
from kernel.graphs.planning import models, preflight, routing, workspace
from kernel.graphs.planning.request import StageStop
from kernel.graphs.planning.state import PlanningState, RunEnv

logger = logging.getLogger(__name__)

_COMPONENT_FIELDS = ("id", "prefix", "description")
_ARTIFACT_FIELDS = ("id", "type", "component", "title")


def _read_index(path: Path, loader: Any) -> dict[str, Any]:
    """Return a store index as an object, empty when the store has none."""
    text = workspace.read_text(path)
    if text is None:
        return {}
    data = loader(text)
    return data if isinstance(data, dict) else {}


def _projected(items: Any, fields: tuple[str, ...]) -> list[dict[str, Any]]:
    """Keep the identifying fields of an index's entries, so the context stays small."""
    return [{name: item.get(name) for name in fields}
            for item in items or [] if isinstance(item, dict)]


def _check_model_settings(state: PlanningState) -> None:
    """Stop before the first model call if any model step's settings cannot be used."""
    settings_file = state.get("settings_file")
    steps = ("triage", "classify", *(f"author_{stage}" for stage in routing.STAGES))
    try:
        for step in steps:
            load_step_settings(step, Path(settings_file) if settings_file else None)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("model step settings are unreadable: %s", exc)
        raise preflight.stop("start_run", "model_settings_unreadable",
                             f"the model step settings cannot be read: {exc}") from exc


def start_run(env: RunEnv, state: PlanningState) -> dict[str, Any]:
    """Check the model settings and the workspace and read the two store indexes."""
    _check_model_settings(state)
    root = Path(state["workspace"])
    branch = workspace.authoring_branch(root)
    dirty = workspace.store_changes(root)
    if dirty:
        raise StageStop("start_run", kind="workspace", code="uncommitted_store_changes", remedy=(
            "the stores must be committed before planning; uncommitted: "
            f"{', '.join(sorted(dirty))}"))
    if state.get("flow"):
        preflight.check_flow(env, state, "start_run", str(state["flow"]),
                             list(state.get("nodes") or []), None)
    criteria = _read_index(root / workspace.AC_ROOT / "index.yaml", yaml.safe_load)
    truth = _read_index(root / workspace.TRUTH_ROOT / "index.json", json.loads)
    runtime.record_step(env.store, env.run_id, "start_run", "code")
    return {
        "branch": branch,
        "ac_index": json.dumps(_projected(criteria.get("components"), _COMPONENT_FIELDS)),
        "product_truth_index": json.dumps({
            "artifacts": _projected(truth.get("artifacts"), _ARTIFACT_FIELDS),
            "entity_registry": truth.get("entity_registry") or []}),
    }


def triage(env: RunEnv, state: PlanningState) -> dict[str, Any]:
    """Model step: how the request relates to what is stored."""
    assignment = {"request": state["request"], "component": state["component"]}
    output = models.run(env, state, "triage", "ac-triage", ("request", "ac_index"), assignment)
    payload = output["payload"]
    return {"route": payload["route"], "triage_parent": payload["parent_l1_id"],
            "existing_acs": list(payload["existing_acs"]),
            "notes": list(payload.get("anomalies") or [])}


def route(env: RunEnv, state: PlanningState) -> dict[str, Any]:
    """Code step: the triage result's route decides what comes next."""
    runtime.record_step(env.store, env.run_id, "route", "code")
    return {}


def classify(env: RunEnv, state: PlanningState) -> dict[str, Any]:
    """Model step: which product-truth artifacts the request needs."""
    output = models.run(
        env, state, "classify", "pt-classifier",
        ("request", "product_truth_index", "ac_index"), {"request": state["request"]})
    payload = output["payload"]
    return {"classification": payload, "pt_outcome": payload["outcome"]}


def _check_analyst(env: RunEnv, state: PlanningState, stages: tuple[str, ...]) -> None:
    """Stop before the first author if the analyst could not take this plan."""
    if state.get("flow"):
        preflight.check_flow(env, state, "choose_stages", str(state["flow"]),
                             list(state.get("nodes") or []), preflight.known_parent(state))
    elif "flow" not in stages and preflight.authors_truth(stages):
        raise preflight.stop("choose_stages", "analyst_needs_a_flow", (
            "the business analyst decomposes a product-truth flow and this run would have "
            "none: name a stored flow in the request, or plan a request that needs a new one"))


def choose_stages(env: RunEnv, state: PlanningState) -> dict[str, Any]:
    """Code step: the stages follow from the route and the classification.

    A project without a product-truth store gets no product-truth stage, as in the
    plan-feature workflow.
    """
    stages = routing.planning_stages(state["route"], state["classification"])
    if not (Path(state["workspace"]) / workspace.TRUTH_ROOT).is_dir():
        logger.warning("no product-truth store: its stages are left out")
        stages = tuple(name for name in stages if not routing.STAGES[name].truth_need)
    if "ba" in stages:
        _check_analyst(env, state, stages)
    runtime.record_step(env.store, env.run_id, "choose_stages", "code")
    return {"stages": list(stages), "stage_index": 0, "stage_ids": {}, "ac_ids": [],
            "saved_artifacts": []}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-31 [python-coder]: The triage's notes are kept for its gate. (#DK-900d-2-vii)
# - 2026-12-29 [python-coder]: A run with no product-truth stage needs no flow. (#DK-900d-1-iii)
# - 2026-12-28 [python-coder]: Model settings are checked before triage is paid. (#DK-900b-2-ii) (#DK-900b-2-iii)
# - 2026-12-25 [python-coder]: The steps before authoring. (#DK-900d-1)
# - 2026-12-25 [python-coder]: Unclean stores and an unusable flow stop the run before a
#   model is called. (#DK-900d-1)
# ====================================================================
