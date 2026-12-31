"""
MODULE: kernel.standalone_agent.families.planning.decisions
GOAL: The two roles that only decide, ac-triage and pt-classifier: what they read, what their
    answer must satisfy and the offline stand-in.
BUSINESS CONTEXT: DK-700a-5-x. Neither may write; the runner writes the one decision file
    from the checked answer.
ARCHITECTURE: One gather / check / stand-in triple per role, listed in family.STAGES. The
    answer's shape is checked by the runner against the repository's output schema first.
"""

from __future__ import annotations

import re
from typing import Any

from kernel.standalone_agent.errors import fail_output_rejected
from kernel.standalone_agent.families.planning import store, validators
from kernel.standalone_agent.families.planning.case import Gathering, PlanningCase

#: The classifier's needs and the author each one dispatches.
NEEDS = (("needs_flow", "flow-author"), ("needs_mock_data", "mock-data-author"),
         ("needs_mockup", "mockup-author"))
#: What each role's instructions tell it to read. The rest of a record or of the index (test
#: notes, history, the per-requirement table) is several times larger and is not sent.
_RECORD_FIELDS = ("id", "title", "component", "level", "status", "criteria", "readiness")
_INDEX_FIELDS = ("entity_registry", "by_component", "by_entity", "artifacts")


def dispatched(expected: dict[str, bool]) -> set[str]:
    """The authoring roles the three needs call for."""
    return {role for need, role in NEEDS if expected.get(need)}


def gather_triage(gathering: Gathering) -> PlanningCase:
    """The request and the component's L0/L1 records; every stored id is known."""
    sources, inputs = gathering.sources, gathering.inputs
    _, stored = store.features(sources, inputs["component"])
    levels = {data["id"]: data.get("level") for data in stored}
    ids = {path.stem for path in store.record_files(sources.workspace)}
    records = [{name: data.get(name) for name in _RECORD_FIELDS} for data in stored]
    return PlanningCase({**inputs, "records": records}, {"ids": ids, "levels": levels})


def check_triage(admitted: Any, answer: dict[str, Any]) -> None:
    """Every named criterion is stored; only 'behavioral' names a parent, and it is an L1."""
    facts = admitted.detail.facts
    unknown = sorted(set(answer["existing_acs"]) - facts["ids"])
    if unknown:
        fail_output_rejected(f"Named criteria are not stored: {', '.join(unknown)}")
    parent = answer["parent_l1_id"]
    if answer["route"] != "behavioral":
        if parent is not None:
            fail_output_rejected("Only the behavioral route names a parent")
    elif facts["levels"].get(parent) != "L1":
        fail_output_rejected(f"The parent {parent} is not a stored L1 of this component")


def stand_in_triage(case: PlanningCase) -> dict[str, Any]:
    """An offline answer naming the first stored L1, if there is one."""
    parents = sorted(name for name, level in case.facts["levels"].items() if level == "L1")
    return {
        "route": "behavioral" if parents else "strategic", "existing_acs": parents[:1],
        "parent_l1_id": parents[0] if parents else None,
        "rationale": "Offline stand-in; the request was not compared.", "anomalies": [],
    }


def gather_classify(gathering: Gathering) -> PlanningCase:
    """The request, the product-truth index and the known component names."""
    index = store.truth_index(gathering.sources)
    names = sorted(store.components(gathering.sources))
    facts = {

        "components": names,
        "entities": index.get("entity_registry") or [],
        "artifacts": [item.get("id") for item in index.get("artifacts") or []
                      if isinstance(item, dict)],
        "request": gathering.inputs["request"], "install_root": gathering.install_root,
    }
    sent = {name: index[name] for name in _INDEX_FIELDS if name in index}
    return PlanningCase({**gathering.inputs, "index": sent, "components": names}, facts)


def _named_in(name: str, anomalies: list[str]) -> bool:
    """True if one anomaly names ``name`` as a word of its own."""
    word = re.compile(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])")
    return any(word.search(str(text)) for text in anomalies)


def _check_names(facts: dict[str, Any], answer: dict[str, Any]) -> None:
    """The request is echoed; component and extended artifact are known, and a new entity is
    announced in the anomalies. The extended artifact is judged only when one is drafted."""
    if answer["request"] != facts["request"]:
        fail_output_rejected("The answer restates another request")
    component = store.component_key(answer["component"])
    if facts["components"] and component not in facts["components"]:
        fail_output_rejected(f"Unknown component: {answer['component']}")
    unannounced = sorted(
        name for name in set(answer["entities"]) - set(facts["entities"])
        if not _named_in(name, answer["anomalies"]))
    if facts["entities"] and unannounced:
        fail_output_rejected(
            f"Entities not in the registry and not named in anomalies: {', '.join(unannounced)}")
    if answer["outcome"] == "none":
        return  # nothing is drafted, so 'decision' and 'extends' say nothing
    extends = answer.get("extends")
    if answer["decision"] == "create" and extends is not None:
        fail_output_rejected("A 'create' decision extends nothing")
    if answer["decision"] == "extend" and extends not in facts["artifacts"]:
        fail_output_rejected(f"The extended artifact is not registered: {extends}")


def check_classify(admitted: Any, answer: dict[str, Any]) -> None:
    """The outcome and dispatch follow from the needs, and every name is known."""
    facts = admitted.detail.facts
    errors = validators.truth_errors(facts["install_root"], "classification", answer)
    if errors:
        fail_output_rejected("; ".join(errors))
    if sorted(answer["dispatch"]) != sorted(dispatched(answer["expected"])):
        fail_output_rejected("The dispatch list does not match the needs")
    _check_names(facts, answer)


def stand_in_classify(case: PlanningCase) -> dict[str, Any]:
    """An offline answer that asks for no artifact."""
    names = case.facts["components"]
    return {
        "request": case.facts["request"],
        "expected": {need: False for need, _ in NEEDS}, "outcome": "none",
        "reason": "Offline stand-in; the request was not classified.", "builds_with": [],
        "component": names[0] if names else "unknown", "entities": [], "decision": "create",
        "extends": None, "dispatch": [], "anomalies": [],
    }


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 21:00 [python-coder]: New module. (#DK-700a-5-x)
# - 2026-12-24 23:00 [python-coder]: A new entity is accepted when the anomalies name it.
#   (#DK-700a-5-x)
# - 2026-12-25 [python-coder]: Both roles are sent only what their instructions read; whole
#   records made the first real triage start with 102,540 tokens. (#DK-900d-1)
# - 2026-12-31 [python-coder]: 'decision' and 'extends' are not judged when the outcome is
#   'none'; a run stopped on an 'extend' that named nothing to draft. (#DK-900d-1-ix)
# ====================================================================
