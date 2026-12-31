"""
MODULE: kernel.standalone_agent.families.planning.truth_checks
GOAL: What the three product-truth authors' proposed files must satisfy before anything is
    published.
BUSINESS CONTEXT: DK-700a-5-x. A stored artifact is only extended, never created again, and
    keeps its records, steps and screens; a changed artifact does not stay approved; nothing
    claims an implementation nobody proved, or another screen's rendering.
ARCHITECTURE: Listed in family.STAGES beside truth's gather functions. Shapes are the
    repository's schemas; the store rules are its product-truth checks
    (validators.truth_errors).
"""

from __future__ import annotations

import json
from pathlib import PurePosixPath
from typing import Any

import jsonschema

from kernel.standalone_agent.errors import fail_output_rejected
from kernel.standalone_agent.families.planning import guard, store, validators


def _document(admitted: Any, schema: str, name: str, text: str) -> dict[str, Any]:
    """One proposed JSON artifact that satisfies its schema."""
    try:
        data = json.loads(text)
        jsonschema.validate(data, admitted.schemas[schema])
    except (ValueError, RecursionError) as exc:
        fail_output_rejected(f"{name} is not readable JSON: {type(exc).__name__}")
    except jsonschema.ValidationError as exc:
        fail_output_rejected(f"{name} breaks the {schema} schema at {exc.json_path}: {exc.message}")
    return data


def _of_component(
    admitted: Any, name: str, data: dict[str, Any], before: dict[str, Any] | None,
) -> None:
    """A new artifact belongs to the classified component, a grown one stays in its own."""
    wanted = before if before else admitted.detail.facts["upstream"]
    if store.component_key(data.get("component")) != store.component_key(wanted.get("component")):
        fail_output_rejected(
            f"{name} belongs to another component than {wanted.get('component')}")


def _named(name: str, data: dict[str, Any], folder: str, suffix: str) -> None:
    """A published name is derived from the artifact's own id."""
    if name != f"{folder}/{data['id']}{suffix}":
        fail_output_rejected(f"{name} is not the file of artifact {data['id']}")


def _only(files: dict[str, str], folder: str, suffixes: tuple[str, ...]) -> None:
    """The role proposes its own kind of artifact and nothing else."""
    wrong = [name for name in files
             if not (name.startswith(f"{folder}/") and name.endswith(suffixes))]
    if wrong:
        fail_output_rejected(f"Only {folder}/ artifacts may be proposed, not {', '.join(wrong)}")


def _no_self_approval(name: str, before: dict[str, Any] | None, data: dict[str, Any]) -> None:
    """A proposal may keep an approval the stored artifact has, never add one."""
    if data.get("readiness") == "approved" and (before or {}).get("readiness") != "approved":
        fail_output_rejected(f"{name}: readiness may not be raised to approved by a proposal")


def _not_approved_if_changed(
    name: str, before: dict[str, Any] | None, data: dict[str, Any],
) -> None:
    """A screen or journey a person approved loses the approval when it changes."""
    _no_self_approval(name, before, data)
    if before and data.get("readiness") == "approved" and data != before:
        fail_output_rejected(f"{name}: a changed artifact may not keep readiness approved")


def _grows(admitted: Any, name: str, before: dict[str, Any] | None) -> None:
    """A stored flow is only extended."""
    if before and admitted.detail.facts["upstream"]["decision"] != "extend":
        fail_output_rejected(
            f"{name} is stored; a 'create' classification may not propose it again")


def _kept(name: str, before: dict[str, Any], after: dict[str, Any]) -> None:
    """An extended dataset keeps every stored record, field and invariant unchanged."""
    lost = set(before.get("invariants", [])) - set(after.get("invariants", []))
    if lost:
        fail_output_rejected(f"{name} drops a stored invariant")
    for entity, stored in before.get("entities", {}).items():
        grown = after["entities"].get(entity, {})
        if not stored.get("fields", {}).items() <= grown.get("fields", {}).items():
            fail_output_rejected(f"{name} changes a stored field of {entity}")
        records = grown.get("records", [])
        if any(record not in records for record in stored.get("records", [])):
            fail_output_rejected(f"{name} changes or loses a stored record of {entity}")


def _by_component(datasets: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The datasets with their components spelled one way, for the canonical-dataset rule."""
    return {name: {**data, "component": store.component_key(data.get("component"))}
            for name, data in datasets.items()}


def check_dataset(admitted: Any, files: dict[str, str]) -> list[str]:
    """Schema, invariants, one canonical dataset per entity and grow-in-place.

    Returns:
        list[str]: One anomaly per proposed entity the registry does not know.
    """
    facts = admitted.detail.facts
    stored = facts["datasets"]
    _only(files, "mock-data", (".mock.json",))
    proposed = {}
    for name, text in files.items():
        data = _document(admitted, "mock-data", name, text)
        _named(name, data, "mock-data", ".mock.json")
        _of_component(admitted, name, data, stored.get(data["id"]))
        proposed[data["id"]] = data
    errors = validators.truth_errors(facts["install_root"], "datasets", {
        "datasets": _by_component({**stored, **proposed}), "proposed": list(proposed)},
        fail_output_rejected)
    if errors:
        fail_output_rejected("\n".join(errors))  # one line each: the repeat cuts by line
    for name, data in proposed.items():
        if name in stored:
            if name not in facts["shown_datasets"]:
                fail_output_rejected(
                    f"mock-data/{name}.mock.json: only a stored dataset that was shown to the "
                    "author in full may be replaced")
            _kept(name, stored[name], data)
        _no_self_approval(f"mock-data/{name}.mock.json", stored.get(name), data)
    entities = {entity for data in proposed.values() for entity in data["entities"]}
    unknown = sorted(entities - set(facts["registry"])) if facts["registry"] else []
    return [f"Entity not in the registry: {entity}" for entity in unknown]


def _rendering_of(identifier: str, data: dict[str, Any]) -> str:
    """The store path of a mockup's rendering."""
    return f"mockups/{PurePosixPath(identifier).parent.as_posix()}/{data.get('renders')}"


def _own_screen(
    stored: dict[str, dict[str, Any]], name: str, data: dict[str, Any], screens: set[str],
) -> None:
    """A screen id is registered once, and a stored mockup keeps its own."""
    before = stored.get(data["id"])
    if before and data["screen"] != before.get("screen"):
        fail_output_rejected(f"{name} loses the stored screen {before.get('screen')}")
    others = {item.get("screen") for key, item in stored.items() if key != data["id"]}
    if data["screen"] in others | screens:
        fail_output_rejected(f"{name}: the screen {data['screen']} belongs to another mockup")
    screens.add(data["screen"])


def _own_rendering(
    admitted: Any, name: str, data: dict[str, Any], files: dict[str, str],
) -> str:
    """The proposed rendering, which is not another mockup's."""
    facts = admitted.detail.facts
    stored, sources = facts["stored"], facts["sources"]
    before = stored.get(data["id"])
    rendering = _rendering_of(data["id"], data)
    if PurePosixPath(data["renders"]).name != data["renders"] or rendering not in files:
        fail_output_rejected(f"{name}: the rendering {data['renders']} was not proposed")
    taken = {_rendering_of(key, item) for key, item in stored.items() if key != data["id"]}
    mine = before is not None and _rendering_of(data["id"], before) == rendering
    if rendering in taken or (store.has_artifact(sources, rendering) and not mine):
        fail_output_rejected(
            f"{name}: the rendering {data['renders']} is stored for something else")
    if mine and data.get("readiness") == "approved" \
            and store.has_artifact(sources, rendering) and files[rendering] != store.stored_text(
                sources, f"{store.TRUTH_ROOT}/{rendering}", "stored rendering"):
        fail_output_rejected(f"{name}: a changed artifact may not keep readiness approved")
    return rendering


def _data_ref(
    name: str, before: dict[str, Any] | None, data: dict[str, Any],
    supplied: dict[str, Any] | None, *, needed: bool = True,
) -> None:
    """The dataset reference is the supplied one or, for a grown artifact, the stored one.

    It may be left out where the classification asks for no mock data.
    """
    kept = (before or {}).get("mock_data_ref")
    allowed = {kept, supplied["id"] if supplied else None} - {None}
    wanted = needed and supplied is not None and not (before and not kept)
    if data.get("mock_data_ref") not in (allowed if wanted or data.get("mock_data_ref")
                                         else {None}):
        fail_output_rejected(f"{name}: mock_data_ref must be the supplied or the stored dataset")


def _screen(admitted: Any, name: str, text: str, screens: set[str],
            files: dict[str, str]) -> str:
    """One proposed mockup; returns its rendering's name."""
    facts = admitted.detail.facts
    data = _document(admitted, "mockup", name, text)
    _named(name, data, "mockups", ".mockup.json")
    before = facts["stored"].get(data["id"])
    _of_component(admitted, name, data, before)
    _own_screen(facts["stored"], name, data, screens)
    _not_approved_if_changed(name, before, data)
    dataset = facts["dataset"]
    _data_ref(name, before, data, dataset,
              needed=facts["upstream"]["expected"]["needs_mock_data"])
    if dataset:
        known = set(dataset["entities"]) | set((before or {}).get("entities", []))
        unknown = sorted(set(data["entities"]) - known)
        if unknown:
            fail_output_rejected(f"{name} names entities the dataset lacks: {', '.join(unknown)}")
    return _own_rendering(admitted, name, data, files)


def check_mockup(admitted: Any, files: dict[str, str]) -> None:
    """Every screen is a mockup with its own HTML rendering, over the dataset when supplied."""
    _only(files, "mockups", (".mockup.json", ".html"))
    screens: set[str] = set()
    renderings = {_screen(admitted, name, text, screens, files)
                  for name, text in files.items() if name.endswith(".mockup.json")}
    orphans = sorted(n for n in files if n.endswith(".html") and n not in renderings)
    if orphans or not renderings:
        fail_output_rejected(f"A rendering without a mockup: {', '.join(orphans) or 'no mockup'}")


def _nodes(flow: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """A flow's steps and branches by id."""
    flow = flow or {}
    return {node["id"]: node for node in [*flow.get("steps", []), *flow.get("branches", [])]}


def _screens(flow: dict[str, Any] | None) -> set[str]:
    """The screens a flow's nodes show."""
    return {node["screen"] for node in _nodes(flow).values() if node.get("screen")}


def _keeps_the_journey(name: str, before: dict[str, Any], flow: dict[str, Any]) -> None:
    """An extended flow keeps its stored steps, screens and scenarios."""
    lost = sorted(set(_nodes(before)) - set(_nodes(flow)))
    if lost:
        fail_output_rejected(f"{name} drops stored steps: {', '.join(lost)}")
    gone = sorted(_screens(before) - _screens(flow))
    if gone:
        fail_output_rejected(f"{name} drops stored screens: {', '.join(gone)}")
    proven = {s["for"] for s in flow.get("acceptance_scenarios", [])}
    silent = sorted({s["for"] for s in before.get("acceptance_scenarios", [])} - proven)
    if silent:
        fail_output_rejected(f"{name} drops the stored scenario of: {', '.join(silent)}")


def _keeps_the_claims(name: str, before: dict[str, Any], node: dict[str, Any]) -> None:
    """A stored step keeps what it implements and its status; a new one has not started."""
    if set(before.get("implements", [])) - set(node.get("implements", [])):
        fail_output_rejected(f"{name}: {node['id']} drops a stored implements entry")
    if node.get("impl_status", "not_started") != before.get("impl_status", "not_started"):
        fail_output_rejected(f"{name}: impl_status of {node['id']} is not proven")


def _claims_nothing_new(
    name: str, before: dict[str, Any] | None, flow: dict[str, Any], ac_ids: set[str],
) -> None:
    """Named criteria exist and no step claims an implementation status of its own."""
    stored = _nodes(before)
    known = ac_ids | {ac for node in stored.values() for ac in node.get("implements", [])}
    for node_id, node in _nodes(flow).items():
        unknown = sorted(set(node.get("implements", [])) - known)
        if unknown:
            fail_output_rejected(f"{name}: implements names no stored criterion: "
                                 f"{', '.join(unknown)}")
        _keeps_the_claims(name, stored.get(node_id, {}), node)


def _proposed_flow(
    admitted: Any, name: str, text: str,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """One proposed flow held to its stored version, when it has one."""
    facts = admitted.detail.facts
    data = _document(admitted, "flow", name, text)
    _named(name, data, "flows", ".flow.json")
    relative = f"flows/{data['id']}.flow.json"
    before = store.stored_json(facts["sources"], relative, "flow") \
        if store.has_artifact(facts["sources"], relative) else None
    _of_component(admitted, name, data, before)
    _grows(admitted, name, before)
    if before and data["id"] not in facts["shown_flows"]:
        fail_output_rejected(
            f"{name}: only a stored flow that was shown to the author may be replaced")
    _not_approved_if_changed(name, before, data)
    if before:
        _keeps_the_journey(name, before, data)
    _claims_nothing_new(name, before, data, set(facts["ac_ids"]))
    _data_ref(name, before, data, facts["dataset"])
    return data, before


def _every_new_step_proven(data: dict[str, Any], before: dict[str, Any] | None) -> None:
    """Each step or branch the proposal adds has an acceptance scenario."""
    silent = sorted(set(_nodes(data)) - set(_nodes(before))
                    - {s["for"] for s in data.get("acceptance_scenarios", [])})
    if silent:
        fail_output_rejected(f"{data['id']}: no acceptance scenario for {', '.join(silent)}")


def check_flow(admitted: Any, files: dict[str, str]) -> None:
    """Schema, structure, stored journey, dataset reference, screens and handoffs."""
    facts = admitted.detail.facts
    _only(files, "flows", (".flow.json",))
    flows, shown, stored = {}, {}, {}
    for name, text in files.items():
        data, before = _proposed_flow(admitted, name, text)
        flows[data["id"]], stored[data["id"]] = data, before
        # A screen the stored flow already shows needs no mockup handed to this run.
        shown.update({f"stored:{screen}": {"screen": screen} for screen in _screens(before)})
    supplied = facts["dataset"]
    refs = {str(flow["mock_data_ref"]) for flow in flows.values() if flow.get("mock_data_ref")}
    datasets = {ref: supplied if supplied and supplied["id"] == ref
                else store.dataset(facts["sources"], ref) for ref in sorted(refs)}
    guard.check_named_paths(facts["sources"], facts["install_root"], flows)
    errors = validators.truth_errors(facts["install_root"], "flows", {
        "flows": flows, "datasets": datasets, "mockups": {**shown, **facts["mockups"]},
        "ac_ids": facts["ac_ids"], "root": str(facts["sources"].workspace)}, fail_output_rejected)
    if errors:
        fail_output_rejected("\n".join(guard.safe_errors(errors)))
    for flow_id, flow in flows.items():
        _every_new_step_proven(flow, stored[flow_id])


# ====================================================================
# DECISION HISTORY
# ====================================================================
# - 2026-12-24 23:00 [python-coder]: Split from truth; holds a proposal to the stored store.
#   (#DK-700a-5-x)
# - 2026-12-24 23:45 [python-coder]: A stored screen may be proposed under any
#   classification; only a shown flow is replaced, and its steps keep their claims.
#   (#DK-700a-5-x)
# - 2026-12-25 [python-coder]: A stored dataset not shown in full may not be replaced, like a
#   flow that was not shown. (#DK-900b-2)
# - 2026-12-30 [python-coder]: Store check findings are refused one per line, so a cut of one
#   line does not drop the other findings. (#DK-900b-2-vii)
# ====================================================================
