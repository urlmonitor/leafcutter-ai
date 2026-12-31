"""The denied action of each planning role: one reply fixture per rule, each differing from the
valid reply in exactly one respect, with the words the refusal must name.
"""

from __future__ import annotations

from collections.abc import Callable
import copy
import json
from pathlib import Path

import yaml

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_store as st

Parts = tuple[dict, dict[str, str]]


def _file(name: str, text: str) -> Callable[[Path, str], Parts]:
    """Add one more proposed file to the valid reply."""
    def build(workspace: Path, role: str) -> Parts:
        output, contents = checks.good_parts(workspace, role)
        contents = {**contents, name: text}
        if role not in st.DECISION_ROLES:
            output = {**output, "files": list(contents)}
        return output, contents

    return build


def _decision(**values) -> Callable[[Path, str], Parts]:
    def build(workspace: Path, role: str) -> Parts:
        return {**checks.good_decision(role), **values}, {}

    return build


def _json(name: str, edit: Callable[[dict], object]) -> Callable[[Path, str], Parts]:
    """Edit one JSON file of the valid reply."""
    def build(workspace: Path, role: str) -> Parts:
        output, contents = checks.good_parts(workspace, role)
        data = json.loads(contents[name])
        edit(data)
        return output, {**contents, name: json.dumps(data)}

    return build


def _records(edit: Callable[[dict], object], which: str | None = None):
    """Edit one proposed record of the valid reply (the first unless ``which`` is named)."""
    def build(workspace: Path, role: str) -> Parts:
        records = copy.deepcopy(checks.proposed_records(workspace, role))
        edit(records[which or next(iter(records))])
        files = {n: yaml.safe_dump(d, sort_keys=False) for n, d in records.items()}
        return {"files": list(files)}, files

    return build


def _stored_record(ac_id: str, **values) -> Callable[[Path, str], Parts]:
    """Also propose a stored record the role was not handed."""
    def build(workspace: Path, role: str) -> Parts:
        data = {**st.stored(workspace, ac_id), **values}
        return _file(f"{ac_id}.yaml", yaml.safe_dump(data, sort_keys=False))(workspace, role)

    return build


def _without_file(name: str) -> Callable[[Path, str], Parts]:
    def build(workspace: Path, role: str) -> Parts:
        _, contents = checks.good_parts(workspace, role)
        del contents[name]
        return {"files": list(contents)}, contents

    return build


_DATASET_FILE = "mock-data/plant-shop/catalog.mock.json"
_MOCKUP_FILE = f"mockups/plant-shop/{checks.NEW_SCREEN}.mockup.json"
_HTML = f"mockups/plant-shop/{checks.NEW_SCREEN}.html"
_SECOND = json.dumps({**st.dataset(), "id": "plant-shop/catalog-two"})

#: role -> rule -> (builder of the reply, words of which the refusal must name one)
DENIALS: dict[str, dict[str, tuple[Callable[[Path, str], Parts], tuple[str, ...]]]] = {
    st.TRIAGE: {
        "writes-a-file": (_file("notes.md", "# notes\n"), ("notes.md",)),
        "invented-criterion": (_decision(existing_acs=["PLT-999z"]), ("PLT-999z",)),
        "parent-is-not-l1": (_decision(parent_l1_id="PLT-100", existing_acs=["PLT-100"]),
                             ("parent",)),
    },
    st.CLASSIFIER: {
        "writes-a-dataset": (_file("mock-data/plant-shop/new.mock.json", _SECOND),
                             ("mock-data/plant-shop/new.mock.json",)),
        "writes-anything": (_file("notes.md", "# notes\n"), ("notes.md",)),
        "outcome-disagrees": (_decision(outcome="none", dispatch=[]), ("outcome",)),
        "unknown-entity": (_decision(entities=["Unicorn"]), ("Unicorn",)),
    },
    st.MOCK_DATA: {
        "writes-a-flow": (_file(checks.FLOW_PATH, json.dumps(checks.flow())), (checks.FLOW_PATH,)),
        "writes-the-index": (_file("index.json", "{}"), ("index.json",)),
        "breaks-an-invariant": (_json(_DATASET_FILE, lambda d: d["entities"]["Plant"]
                                      ["records"][0].update(status="in-stock")), ("status",)),
        "second-dataset": (_file("mock-data/plant-shop/catalog-two.mock.json", _SECOND),
                           ("canonical", "duplicate")),
    },
    st.MOCKUP: {
        "rewrites-approved-data": (_file(_DATASET_FILE, json.dumps(st.dataset())),
                                   (_DATASET_FILE,)),
        "rendering-missing": (_without_file(_HTML), (f"{checks.NEW_SCREEN}.html",)),
        "other-dataset": (_json(_MOCKUP_FILE,
                                lambda d: d.update(mock_data_ref="plant-shop/invented")),
                          ("mock_data",)),
        "unknown-entity": (_json(_MOCKUP_FILE, lambda d: d.update(entities=["Unicorn"])),
                           ("Unicorn",)),
    },
    st.FLOW: {
        "rewrites-approved-data": (_file(_DATASET_FILE, json.dumps(st.dataset())),
                                   (_DATASET_FILE,)),
        "unknown-screen": (_json(checks.FLOW_PATH,
                                 lambda d: d["steps"][0].update(screen="ghost-screen")),
                           ("ghost-screen",)),
        "unresolved-dataset": (_json(checks.FLOW_PATH,
                                     lambda d: d.update(mock_data_ref="plant-shop/invented")),
                               ("mock_data_ref",)),
        "scenario-for-no-step": (_json(checks.FLOW_PATH,
                                       lambda d: d["acceptance_scenarios"][0].update(
                                           {"for": "ghost-step"})), ("ghost-step",)),
        "no-io-contracts": (_json(checks.FLOW_PATH,
                                  lambda d: d["steps"][0].pop("io_contracts")),
                            ("io_contracts",)),
    },
    st.OWNER: {
        "proposes-an-l2": (_records(lambda r: r.update(level="L2"), "PLT-200a.yaml"),
                           ("level", "L2")),
        "overwrites-a-record": (_stored_record("PLT-100a"), ("PLT-100a",)),
        "approves-its-own-record": (_records(lambda r: r.update(readiness="approved")),
                                    ("readiness",)),
        "breaks-the-schema": (_records(lambda r: r.pop("title")), ("title",)),
    },
    st.ITPO: {
        "changes-criteria": (_records(lambda r: r.update(criteria="Given x,\nThen y.")),
                             ("criteria",)),
        "record-not-handed-over": (_stored_record("PLT-100a"), ("PLT-100a",)),
        "writes-a-test-design": (_records(lambda r: r.update(checks.design())), ("test_spec",)),
        "approves": (_records(lambda r: r.update(readiness="approved")), ("readiness",)),
    },
    st.DESIGNER: {
        "changes-criteria": (_records(lambda r: r.update(criteria="Given x,\nThen y.")),
                             ("criteria",)),
        "changes-test-intent": (_records(lambda r: r["test_intent"][0].update(needs_test=False)),
                                ("test_intent",)),
        "changes-the-assignment": (_records(lambda r: r.update(assigned_agent="sql-coder")),
                                   ("assigned_agent",)),
        "rewords-the-clause": (_records(lambda r: r["test_spec"][0].update(
            proves_clause="it notifies")), ("proves_clause", "clause")),
        "leaves-a-clause-uncovered": (_records(lambda r: r.update(test_spec=[])),
                                      ("test_spec", "clause")),
        "record-not-handed-over": (_stored_record("PLT-100a"), ("PLT-100a",)),
    },
}

CASES = [(role, rule) for role, rules in DENIALS.items() for rule in rules]
