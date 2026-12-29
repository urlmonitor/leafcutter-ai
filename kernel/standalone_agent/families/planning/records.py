"""
MODULE: kernel.standalone_agent.families.planning.records
GOAL: The product-owner and the it-po: what each reads, what its records may set or change and
    the offline stand-in; and the rules any handed-over record keeps.
BUSINESS CONTEXT: DK-700a-5-x. The product-owner adds new L0/L1 drafts and sets only what a
    draft may. The it-po returns exactly the handed records and adds or updates its own fields;
    splitting a record is not supported in a standalone run. None approves anything.
ARCHITECTURE: One gather / check / stand-in triple per role, listed in family.STAGES; the
    test-designer's is in design and uses handed() from here. Every record satisfies the
    repository's requirement schema. Which fields a role may write is its profile's data.
"""

from __future__ import annotations

from datetime import date
import json
import re
from string import ascii_lowercase
from typing import Any

import jsonschema
import yaml

from kernel.standalone_agent.errors import fail_admission, fail_output_rejected
from kernel.standalone_agent.families.planning import guard, handoff, store
from kernel.standalone_agent.families.planning.case import Gathering, PlanningCase

_CLAUSE = re.compile(r"^\s*(Then|And|But)\s+(.*)$")
#: A planner adds these once; a stored value is a decision it may not replace.
_FROZEN_WHEN_SET = frozenset({"implements_pattern", "pattern_bindings"})
_REGISTRY = "config/agent_registry.json"
_STRATEGY = {"vision": "docs/vision.md", "roadmap": "docs/roadmap.json"}
#: What the product-owner is shown of each stored record; test notes and history are not sent,
#: nor the criteria below the goals: a large component's feature texts alone exceed the rest.
_FEATURE_FIELDS = (
    "id", "title", "component", "level", "status", "criteria", "readiness", "depends_on",
)
#: What a new L0/L1 draft may set.
_DRAFT_FIELDS = frozenset({
    "id", "title", "component", "components", "level", "status", "readiness", "priority",
    "criteria", "origin_agent", "created", "depends_on", "work_status", "req_status",
    "documentation_triggers", "documentation_rationale", "roadmap_phase", "notes", "doc_links",
    "risk_surface", "parent", "covered_by", "implemented_by", "amended_by", "superseded_by",
})
#: The role text's records show these; a new draft may hold them only empty.
_EMPTY_IN_A_DRAFT = ("delivers_to", "expects_from")
#: Added to the product-owner's live call.
NOTE = """This step writes only L0 and L1 requirement records, also when the request asks for a
number of requirements: never add an L2 or deeper record to reach or fill that number. L2 and
below are the business analyst's later step. Set status to "active" in every record.
covered_by names only records of this same answer, so an L1 leaves it empty here.
Propose at most one L1 in this step: name further features in the anomalies, do not write them.
Leave documentation_triggers out here, and set priority to "medium" in every record.
"""


def _parsed(name: str, text: str) -> dict[str, Any]:
    """One proposed record as an object named after its id."""
    data = guard.reply_yaml(name, text)
    if not isinstance(data, dict) or not all(isinstance(key, str) for key in data):
        fail_output_rejected(f"{name} is not a record")
    if name != f"{data.get('id')}.yaml":
        fail_output_rejected(f"{name} is not named after its record id")
    return data


def _valid(admitted: Any, name: str, data: dict[str, Any]) -> None:
    """The record satisfies the repository's requirement schema."""
    try:
        jsonschema.validate(data, admitted.schemas["ac-store"])
    except jsonschema.ValidationError as exc:
        fail_output_rejected(
            f"{name} breaks the requirement schema at {exc.json_path}: {exc.message[:300]}")
    except (TypeError, RecursionError) as exc:
        fail_output_rejected(f"{name} cannot be checked: {type(exc).__name__}")


def _strategy(gathering: Gathering) -> dict[str, str]:
    """The vision and the roadmap, when they exist inside the granted read roots."""
    return {
        name: gathering.sources.read(path, name) for name, path in _STRATEGY.items()
        if guard.may_open_design(gathering.install_root, gathering.sources, path)
    }


def _shown(data: dict[str, Any]) -> dict[str, Any]:
    """The fields of one stored record the product-owner is sent."""
    return {key: data[key] for key in _FEATURE_FIELDS
            if key in data and (key != "criteria" or data.get("level") == "L0")}


def gather_features(gathering: Gathering) -> PlanningCase:
    """The request, the component's stored L0/L1 records and the product's direction."""
    sources, inputs = gathering.sources, gathering.inputs
    prefix, stored = store.features(sources, inputs["component"])
    ids = {path.stem for path in store.record_files(sources.workspace)}
    facts = {"prefix": prefix, "ids": ids, "component": inputs["component"],
             "levels": {data["id"]: data.get("level") for data in stored}}
    unsent = sorted({key for data in stored for key in data} - set(_FEATURE_FIELDS))
    return PlanningCase({**inputs, "id_prefix": prefix,
                         "records": [_shown(data) for data in stored],
                         "records_fields": sorted(_FEATURE_FIELDS),
                         "records_left_out": ["criteria of L1 records", *unsent],
                         **_strategy(gathering), "today": date.today().isoformat()}, facts)


def _check_shape(facts: dict[str, Any], name: str, data: dict[str, Any]) -> None:
    """A new feature record is an L0 or L1 of this component with an id of that level."""
    shape = {"L0": rf"{facts['prefix']}-\d+", "L1": rf"{facts['prefix']}-\d+[a-z]+"}
    if data.get("level") not in shape:
        fail_output_rejected(f"{name}: level {data.get('level')} is not L0 or L1")
    if not re.fullmatch(shape[data["level"]], str(data.get("id"))):
        fail_output_rejected(f"{name}: the id does not fit a level {data['level']} record")
    if store.component_key(data.get("component")) != store.component_key(facts["component"]):
        fail_output_rejected(f"{name} belongs to another component")


def _check_draft(name: str, data: dict[str, Any], proposed: set[str]) -> None:
    """A new record is a draft: it claims no work, approval, verification or history."""
    empty = {field for field in _EMPTY_IN_A_DRAFT if data.get(field) is None}
    foreign = sorted(set(data) - _DRAFT_FIELDS - empty)
    if foreign:
        fail_output_rejected(f"{name}: fields a new draft may not set: {', '.join(foreign)}")
    rules = (
        ("readiness", data.get("readiness") == "draft"),
        ("work_status", data.get("work_status", "todo") == "todo"),
        ("req_status", data.get("req_status") in (None, "draft", "active")),
        ("priority", data.get("priority") in (None, "medium")),
        ("superseded_by", data.get("superseded_by") is None),
        ("implemented_by", not data.get("implemented_by")),
        ("amended_by", not data.get("amended_by")),
        ("covered_by", set(data.get("covered_by") or []) <= proposed),
    )
    broken = [field for field, holds in rules if not holds]
    if broken:
        fail_output_rejected(f"{name} claims what a new draft may not: {', '.join(broken)}")


def _check_parent(ac_id: str, data: dict[str, Any], goals: set[str]) -> None:
    """A feature hangs under the goal its own id names."""
    listed = data.get("depends_on")
    parents = [str(parent) for parent in listed] if isinstance(listed, list) else []
    goal = ac_id.rstrip(ascii_lowercase)
    if goal not in goals or goal not in parents:
        fail_output_rejected(f"{ac_id} must depend on its L0 {goal}, stored or proposed")


def check_features(admitted: Any, files: dict[str, str]) -> None:
    """Only new L0/L1 drafts, schema-valid, each L1 under its own L0."""
    facts = admitted.detail.facts
    proposed = {}
    for name, text in files.items():
        data = _parsed(name, text)
        if data.get("id") in facts["ids"]:
            fail_output_rejected(f"{data['id']} is already stored and may not be proposed")
        proposed[data["id"]] = data
    for ac_id, data in proposed.items():
        name = f"{ac_id}.yaml"
        _check_shape(facts, name, data)
        _check_draft(name, data, set(proposed))
        _valid(admitted, name, data)
    goals = {i for i, level in facts["levels"].items() if level == "L0"}
    goals |= {i for i, data in proposed.items() if data["level"] == "L0"}
    for ac_id, data in proposed.items():
        if data["level"] == "L1":
            _check_parent(ac_id, data, goals)


def _agents(gathering: Gathering) -> list[dict[str, Any]]:
    """The installed agent registry: who may be assigned and what each does."""
    try:
        data = json.loads((gathering.install_root / _REGISTRY).read_text(encoding="utf-8"))
        return [{key: agent.get(key) for key in ("id", "name", "role", "selection_criteria",
                                                  "produces")}
                for agent in data["agents"] if not agent.get("deprecated")]
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        fail_admission(f"Unreadable installed agent registry: {type(exc).__name__}")


def gather_enrich(gathering: Gathering) -> PlanningCase:
    """The handed-over records and the agents that may build them."""
    stored = {data["id"]: data for data in handoff.records(gathering)}
    return PlanningCase({"records": list(stored.values()), "agents": _agents(gathering)},
                        {"records": stored})


def _same(left: Any, right: Any) -> bool:
    """Equal values of the same JSON types."""
    return json.dumps(left, sort_keys=True, default=str) == json.dumps(
        right, sort_keys=True, default=str)


def _changed(
    before: dict[str, Any], data: dict[str, Any], own: tuple[str, ...], exempt: set[str],
) -> list[str]:
    """Stored fields the role removed, or changed without owning them."""
    changed = []
    for key, value in before.items():
        if key == "readiness" or key in exempt:
            continue
        frozen = key not in own or (key in _FROZEN_WHEN_SET and value is not None)
        if key not in data or (frozen and not _same(data[key], value)):
            changed.append(key)
    return sorted(changed)


def handed(
    admitted: Any, files: dict[str, str], exempt: dict[str, set[str]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Exactly the handed records, every foreign value kept and only own fields written.

    Args:
        admitted: The admitted run.
        files: The proposed record files.
        exempt: Per record id, further stored fields the caller checks itself.

    Returns:
        dict: The proposed records by id.

    Raises:
        OutputRejectedError: If the set of records, a field or the schema does not hold.
    """
    stored = admitted.detail.facts["records"]
    expected = {f"{ac_id}.yaml" for ac_id in stored}
    if set(files) != expected:
        wrong = sorted(set(files) ^ expected)
        fail_output_rejected(
            f"Exactly the handed records must be returned: {', '.join(wrong)}; splitting a "
            "record is not supported in a standalone run")
    own = admitted.profile.own_fields
    proposed = {}
    for name, text in files.items():
        data = _parsed(name, text)
        before = stored[data["id"]]
        skipped = (exempt or {}).get(data["id"], set())
        changed = _changed(before, data, own, skipped)
        if changed:
            fail_output_rejected(f"{name}: stored fields were changed: {', '.join(changed)}")
        foreign = sorted(set(data) - set(before) - set(own) - skipped - {"readiness"})
        if foreign:
            fail_output_rejected(f"{name}: fields this role may not write: {', '.join(foreign)}")
        if data.get("readiness") not in (before.get("readiness"), "reviewed"):
            fail_output_rejected(f"{name}: readiness may only become reviewed")
        _valid(admitted, name, data)
        proposed[data["id"]] = data
    return proposed


def check_enrich(admitted: Any, files: dict[str, str]) -> None:
    """Each handed record gains its builder and its test intent or why it needs no test."""
    for ac_id, data in handed(admitted, files).items():
        before = admitted.detail.facts["records"][ac_id]
        if not data.get("assigned_agent"):
            fail_output_rejected(f"{ac_id}: assigned_agent is missing")
        if data.get("test_required") is not False and not data.get("test_intent"):
            fail_output_rejected(f"{ac_id}: test_intent is missing")
        if data.get("test_required") is False and not data.get("test_rationale"):
            fail_output_rejected(f"{ac_id}: test_rationale is missing for test_required false")
        if data.get("hold_reason") not in (before.get("hold_reason"), "reference file pending"):
            fail_output_rejected(f"{ac_id}: hold_reason may only mark a pending reference file")


def dumped(records: list[dict[str, Any]]) -> dict[str, str]:
    """The proposed files of records."""
    return {f"{data['id']}.yaml": yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
            for data in records}


def stand_in_features(case: PlanningCase) -> dict[str, str]:
    """A new L0 and L1 under the next free number."""
    facts, request = case.facts, case.evidence["request"]
    pattern = re.compile(rf"{facts['prefix']}-(\d+)")
    taken = [int(m.group(1)) for m in map(pattern.match, facts["ids"]) if m]
    number = max(taken, default=0) // 100 * 100 + 100
    root = f"{facts['prefix']}-{number}"
    shared = {
        "component": facts["component"], "components": [facts["component"].replace("-", "_")],
        "status": "active", "readiness": "draft", "work_status": "todo",
        "origin_agent": "product-owner", "created": date.today().isoformat(),
        "criteria": f"Offline stand-in; no value statement was written for: {request}",
    }
    return dumped([
        {"id": root, "title": "Offline stand-in goal", "level": "L0", "depends_on": [], **shared},
        {"id": f"{root}a", "title": "Offline stand-in feature", "level": "L1",
         "depends_on": [root], **shared},
    ])


def _clauses(criteria: str) -> list[str]:
    """The outcome clauses: the Then line and the And lines after it."""
    found: list[str] = []
    for line in criteria.splitlines():
        match = _CLAUSE.match(line)
        if match and (found or match.group(1) == "Then"):
            found.append(match.group(2).strip())
    return found or [criteria.strip()]


def _planned(data: dict[str, Any]) -> dict[str, Any]:
    """One record with placeholder planning fields where it has none."""
    added = {
        "assigned_agent": "python-coder", "change_target": ["code"], "test_required": True,
        "estimated_complexity": "S",
        "test_intent": [{"clause": clause, "needs_test": True, "reason": "Offline stand-in."}
                        for clause in _clauses(str(data.get("criteria", "")))],
    }
    # A stored value stays as it is; only what is missing gets a placeholder.
    return {**added, **{key: value for key, value in data.items()
                        if value is not None or key not in added}, "readiness": "reviewed"}


def stand_in_enrich(case: PlanningCase) -> dict[str, str]:
    """Each handed record with placeholder planning fields."""
    return dumped([_planned(data) for data in case.facts["records"].values()])


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 21:00 [python-coder]: New module. (#DK-700a-5-x)
# - 2026-12-24 23:00 [python-coder]: it-po updates its own fields; a new draft sets only draft
#   fields; a feature hangs under the goal of its id; the designer moved to design.
#   (#DK-700a-5-x)
# - 2026-12-25 [python-coder]: The product-owner is sent the fields it reads of each record.
#   (#DK-900b-2)
# - 2026-12-25 [python-coder]: Criteria are sent for L0 records only and what is left out is
#   named: one component's prompt measured 134,072 tokens. (#DK-900b-2)
# - 2026-12-29 [python-coder]: A draft may hold empty contract fields, as the role text's records
#   do, and the step says it writes L0 and L1 only: a first real draft was refused.
#   (#DK-900d-1-v)
# ====================================================================
