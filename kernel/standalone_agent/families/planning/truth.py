"""
MODULE: kernel.standalone_agent.families.planning.truth
GOAL: The three product-truth authors: what each reads from the upstream results and the
    stored product-truth, and its offline stand-in.
BUSINESS CONTEXT: DK-700a-5-x. Whether an artifact is new or grown follows from what is
    stored; the classification says which artifacts the request needs and is otherwise a hint.
ARCHITECTURE: One gather / stand-in pair per role, listed in family.STAGES with its check in
    truth_checks. Proposed names are relative to the product-truth store.
"""

from __future__ import annotations

from datetime import date
import html
import json
from typing import Any

from kernel.standalone_agent import schemas
from kernel.standalone_agent.errors import fail_admission
from kernel.standalone_agent.families.planning import existing, store, validators
from kernel.standalone_agent.families.planning.case import Gathering, PlanningCase
from kernel.standalone_agent.families.planning.decisions import dispatched


def _upstream(gathering: Gathering) -> dict[str, Any]:
    """The supplied classification, consistent, for this request and dispatching this role."""
    inputs = gathering.inputs
    data = store.supplied_json(gathering.sources, inputs["classification"], "classification")
    schemas.validate_against(gathering.install_root, "pt-classifier-output", data)
    errors = validators.truth_errors(gathering.install_root, "classification", data)
    if errors:
        fail_admission(f"Inconsistent classification: {'; '.join(errors)}")
    if data["request"] != inputs["request"]:
        fail_admission("The classification answers another request")
    wanted = dispatched(data["expected"])
    if gathering.role not in wanted or gathering.role not in data["dispatch"]:
        fail_admission(f"The classification does not dispatch {gathering.role}")
    return data


def _case(gathering: Gathering, evidence: dict[str, Any], **facts: Any) -> PlanningCase:
    """The case of one author: the classification is always part of what it sees."""
    facts.update(install_root=gathering.install_root, sources=gathering.sources)
    return PlanningCase({"request": gathering.inputs["request"], **evidence}, facts)


def _supplied_dataset(gathering: Gathering) -> dict[str, Any]:
    """The supplied dataset, satisfying the repository's mock-data schema."""
    data = store.dataset(gathering.sources, gathering.inputs["mock_data"])
    schemas.validate_against(gathering.install_root, "mock-data", data)
    return data


def gather_dataset(gathering: Gathering) -> PlanningCase:
    """The classification, the datasets to grow in full and the others by name."""
    upstream = _upstream(gathering)
    stored = store.all_datasets(gathering.sources)
    registry = store.truth_index(gathering.sources).get("entity_registry") or []
    full = existing.to_extend(stored, upstream)
    evidence = {"classification": upstream,
                "datasets": {name: data for name, data in stored.items() if name in full},
                "other_datasets": existing.named_datasets(stored, full), "entity_registry": registry}
    return _case(gathering, evidence, upstream=upstream, datasets=stored, registry=registry,
                 shown_datasets=full)


def gather_mockup(gathering: Gathering) -> PlanningCase:
    """The classification, the dataset, the stored screens and the app's design system."""
    upstream = _upstream(gathering)
    data = None
    if gathering.inputs.get("mock_data"):
        data = _supplied_dataset(gathering)
    elif upstream["expected"]["needs_mock_data"]:
        fail_admission("The classification says needs_mock_data, so mock_data is required")
    stored = store.all_mockups(gathering.sources)
    evidence = {"classification": upstream, "dataset": data,
                **existing.design_evidence(gathering, stored, upstream)}
    return _case(gathering, evidence, upstream=upstream, dataset=data, stored=stored)


def gather_flow(gathering: Gathering) -> PlanningCase:
    """The classification, any dataset and mockups given and the flow being extended.

    Neither mock data nor mockups is required here: the classifier has no outcome for a code
    journey (needs_flow alone is inconsistent), so such a journey arrives as a full set
    and has neither. A screen a new step shows must still be one of the handed mockups.
    """
    upstream = _upstream(gathering)
    data = _supplied_dataset(gathering) if gathering.inputs.get("mock_data") else None
    names = gathering.inputs.get("mockups", [])
    screens = {name: store.mockup(gathering.sources, name) for name in names}
    for screen in screens.values():
        schemas.validate_against(gathering.install_root, "mockup", screen)
    ids = [path.stem for path in store.record_files(gathering.sources.workspace)]
    index = store.truth_index(gathering.sources)
    stored = existing.extended_flows(gathering, upstream)
    wanted = [*upstream["entities"], *(
        name for known in (*stored.values(), *screens.values())
        for name in known.get("entities", []))]
    evidence = {
        "classification": upstream, "dataset": existing.wired_dataset(data, wanted), "mockups": screens,
        "stored_flows": stored,
        "component_flows": existing.component_flows(index, upstream["component"]),
    }
    return _case(gathering, evidence, upstream=upstream, dataset=data, mockups=screens,
                 ac_ids=ids, shown_flows=set(stored))


def stand_in_dataset(case: PlanningCase) -> dict[str, str]:
    """The extended dataset with the next version, or an empty new one."""
    upstream = case.facts["upstream"]
    extends = upstream.get("extends")
    if extends in case.facts["datasets"]:
        data = dict(case.facts["datasets"][extends])
        data["version"] = int(data.get("version", 1)) + 1
    else:
        data = {
            "id": f"{upstream['component']}/stand-in", "component": upstream["component"],
            "status": "active", "readiness": "draft", "version": 1,
            "entities": {name: {"fields": {"id": "string"}, "records": []}
                         for name in upstream["entities"]},
        }
    return {f"mock-data/{data['id']}.mock.json": json.dumps(data, indent=2)}


def stand_in_mockup(case: PlanningCase) -> dict[str, str]:
    """One stand-in screen listing the dataset's records."""
    data, component = case.facts["dataset"], case.facts["upstream"]["component"]
    group = data["id"].split("/")[0] if data else "stand-in"
    entities = data["entities"] if data else {}
    rows = [item for entity in entities.values() for item in entity.get("records", [])]
    body = "".join(f"<li>{html.escape(str(item.get('name', item.get('id'))))}</li>\n"
                   for item in rows)
    mockup = {
        "id": f"{group}/stand-in", "component": component, "screen": "stand-in",
        "title": "Stand-in screen", "summary": "Offline stand-in; no screen was designed.",
        "entities": sorted(entities) or list(case.facts["upstream"]["entities"]), "source": "mock",
        "renders": "stand-in.html", "status": "active", "readiness": "draft", "version": 1,
        "provenance": [{"action": "authored", "by": "mockup-author",
                        "date": date.today().isoformat()}],
        **({"mock_data_ref": data["id"]} if data else {}),
    }
    return {
        f"mockups/{group}/stand-in.mockup.json": json.dumps(mockup, indent=2),
        f"mockups/{group}/stand-in.html":
            f"<!doctype html>\n<title>Stand-in</title>\n<ul>\n{body}</ul>\n",
    }


def stand_in_flow(case: PlanningCase) -> dict[str, str]:
    """A one-step journey over the first supplied screen."""
    data = case.facts["dataset"]
    group = data["id"].split("/")[0] if data else "stand-in"
    screens = [screen["screen"] for screen in case.facts["mockups"].values()]
    flow = {
        "id": f"{group}/stand-in", "component": case.facts["upstream"]["component"],
        "name": "Stand-in journey", "summary": "Offline stand-in; no journey was designed.",
        "kind": "user", "source": "mock", "realization": "spec", "status": "active",
        "readiness": "draft", "version": 1,
        "entities": sorted(data["entities"]) if data else [],
        **({"mock_data_ref": data["id"]} if data else {}),
        "steps": [{
            "id": "open-screen", "label": "Open the screen", "order": 1,
            **({"screen": screens[0]} if screens else {}),
            "description": "Offline stand-in step; a person opens the screen.",
            "actor_kind": "human",
            "io_contracts": {"not_applicable": "A person reads a screen; no JSON is handed on."},
        }],
        "acceptance_scenarios": [{"for": "open-screen", "given": "the stand-in screen",
                                  "when": "a person opens it", "then": "it is shown"}],
    }
    return {f"flows/{group}/stand-in.flow.json": json.dumps(flow, indent=2)}


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 21:00 [python-coder]: New module. (#DK-700a-5-x)
# - 2026-12-24 23:00 [python-coder]: Checks moved to truth_checks; the stored flow, screens and
#   design sources are sent; mock_data and mockups follow the classification. (#DK-700a-5-x)
# - 2026-12-24 23:45 [python-coder]: The flows shown to the author are kept for the check.
#   (#DK-700a-5-x)
# - 2026-12-25 [python-coder]: Authors are sent the datasets and records they work on; the rest
#   is named. (#DK-900b-2)
# - 2026-12-25 [python-coder]: The flow author keeps the records of entities the handed screens
#   show. (#DK-900b-2)
# ====================================================================
