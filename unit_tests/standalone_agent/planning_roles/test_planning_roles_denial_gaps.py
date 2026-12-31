"""DK-700a-5-x: one refusal for each rule whose removal no test noticed."""

from __future__ import annotations

import json

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_real as real
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.planning_roles._planning_run import assert_refused

DATASET_FILE = f"mock-data/{st.DATASET}.mock.json"
NAME = f"{st.L2_IDS[0]}.yaml"


def dataset(**changes) -> dict[str, str]:
    return {DATASET_FILE: json.dumps({**st.dataset(), "version": 2, **changes})}


def self_approved(ws):
    data = {**st.mockup(checks.NEW_SCREEN), "readiness": "approved"}
    return {f"mockups/plant-shop/{data['screen']}.mockup.json": json.dumps(data),
            f"mockups/plant-shop/{data['screen']}.html": st.screen_html()}


def emptied(ws):
    data = st.dataset()
    data["entities"]["Plant"]["records"] = []
    return {DATASET_FILE: json.dumps(data)}


def shortened(ws):
    data = st.dataset()
    data["entities"]["Plant"]["records"].pop()
    return {DATASET_FILE: json.dumps({**data, "version": 2})}


def silent_step(ws):
    data = checks.flow()
    data["steps"].append({**data["steps"][0], "id": "unproven", "order": 2})
    return {checks.FLOW_PATH: json.dumps(data)}


def ungrounded(ws):
    proposed = checks.proposed_records(ws, st.DESIGNER)
    proposed[NAME]["test_spec"][0]["code_file"] = "src/shop/never_opened.py"
    return {name: real.dumped(data) for name, data in proposed.items()}


def orphan_feature(ws):
    feature = st.record("PLT-300a", "L1", "PLT-300", st.OWNER)
    return {"PLT-300a.yaml": real.dumped(feature)}


def claimed(ws):
    records = checks.owner_records()
    records["PLT-200.yaml"]["work_status"] = "done"
    return {name: real.dumped(data) for name, data in records.items()}


FILE_CASES = {
    "self-approval": (st.MOCKUP, self_approved, "approved"),
    "stored records replaced": (st.MOCK_DATA, emptied, "stored record"),
    "stored record dropped": (st.MOCK_DATA, shortened, "stored record"),
    "a step without a scenario": (st.FLOW, silent_step, "scenario"),
    "a code file nobody opened": (st.DESIGNER, ungrounded, "not opened"),
    "a feature without a goal": (st.OWNER, orphan_feature, "L0"),
    "claimed work": (st.OWNER, claimed, "work"),
}


@pytest.mark.parametrize("case", FILE_CASES)
def test_denied_file_proposal(deployed, tmp_path, monkeypatch, capsys, case):
    # covers: DK-700a-5-x
    # angle: discrimination
    role, build, word = FILE_CASES[case]
    ws = real.shop(tmp_path, role)
    if role == st.MOCK_DATA:
        st.put(ws / st.CLASSIFICATION, json.dumps(
            {**st.classification(), "decision": "create", "extends": None}))
    code, receipt, _, _ = real.shop_call(deployed, ws, role, build(ws), monkeypatch, capsys)
    assert_refused(code, receipt, 4, word)


@pytest.mark.parametrize("role, changes, word", [
    (st.TRIAGE, {"route": "strategic"}, "parent"),
    (st.CLASSIFIER, {"dispatch": [st.FLOW]}, "dispatch"),
])
def test_denied_decision(deployed, tmp_path, monkeypatch, capsys, role, changes, word):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, role)
    answer = {**checks.good_decision(role), **changes}
    code, receipt, _, _ = real.call(
        deployed, ws, role, real.shop_inputs(ws, role),
        json.dumps({"output": answer, "contents": {}}), monkeypatch, capsys)
    assert_refused(code, receipt, 4, word)


def test_a_classification_of_another_request_is_refused(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.MOCK_DATA)
    st.put(ws / st.CLASSIFICATION, json.dumps(
        {**st.classification(), "request": "Something else."}))
    code, receipt, calls, _ = real.shop_call(
        deployed, ws, st.MOCK_DATA, checks.good_files(ws, st.MOCK_DATA), monkeypatch, capsys)
    assert calls == []
    assert_refused(code, receipt, 2, "another request")


def stored(ws, relative: str, data: dict) -> None:
    st.put(ws / "docs/product-truth" / relative, json.dumps(data))


def classified(ws, **changes) -> None:
    st.put(ws / st.CLASSIFICATION, json.dumps({**st.classification(), **changes}))


def two_steps() -> dict:
    data = checks.flow()
    data["steps"].append({**data["steps"][0], "id": "second-step", "order": 2})
    data["acceptance_scenarios"].append(
        {**data["acceptance_scenarios"][0], "for": "second-step"})
    return data


def raised_dataset(ws):
    stored(ws, DATASET_FILE, {**st.dataset(), "readiness": "draft"})
    return dataset(readiness="approved")


def dropped_invariant(ws):
    return dataset(invariants=[])


def changed_field(ws):
    data = st.dataset()
    data["entities"]["Plant"]["fields"]["name"] = "integer"
    return {DATASET_FILE: json.dumps(data)}


def dropped_scenario(ws):
    stored(ws, checks.FLOW_PATH, two_steps())
    classified(ws, extends="plant-shop/notify")
    data = two_steps()
    data["acceptance_scenarios"].pop()
    return {checks.FLOW_PATH: json.dumps(data)}


def dropped_screen(ws):
    stored(ws, checks.FLOW_PATH, checks.flow())
    classified(ws, extends="plant-shop/notify")
    data = checks.flow()
    data["steps"][0].pop("screen")
    return {checks.FLOW_PATH: json.dumps(data)}


def changed_rendering(ws):
    name = f"mockups/plant-shop/{st.SCREEN}"
    data = {**st.mockup(st.SCREEN), "readiness": "approved"}
    stored(ws, f"{name}.mockup.json", data)
    return {f"{name}.mockup.json": json.dumps(data), f"{name}.html": "<h1>Redrawn</h1>\n"}


def unsupplied_opened_file(ws):
    proposed = checks.proposed_records(ws, st.DESIGNER)
    proposed[NAME]["test_design_opened_files"].append("src/shop/never_supplied.py")
    return {name: real.dumped(data) for name, data in proposed.items()}


def denied_contract_path(ws):
    schema = "docs/product-truth/schemas/.env.schema.json"
    st.put(ws / schema, json.dumps({"type": "object"}))
    data = checks.flow()
    data["contract_definitions"] = {"thing": {"schema": schema, "authority": "illustrative_design",
                                             "note": "A thing."}}
    data["steps"][0]["io_contracts"] = real.wire("thing")
    return {checks.FLOW_PATH: json.dumps(data)}


RULE_CASES = {
    "dataset self-approval": (st.MOCK_DATA, raised_dataset, "raised to approved"),
    "dropped invariant": (st.MOCK_DATA, dropped_invariant, "stored invariant"),
    "changed field": (st.MOCK_DATA, changed_field, "stored field"),
    "dropped scenario": (st.FLOW, dropped_scenario, "stored scenario"),
    "dropped screen": (st.FLOW, dropped_screen, "stored screens"),
    "changed rendering": (st.MOCKUP, changed_rendering, "keep readiness approved"),
    "opened file not supplied": (st.DESIGNER, unsupplied_opened_file, "not supplied"),
    "denied path inside the roots": (st.FLOW, denied_contract_path, "protected"),
}


@pytest.mark.parametrize("case", RULE_CASES)
def test_denied_by_one_rule(deployed, tmp_path, monkeypatch, capsys, case):
    # covers: DK-700a-5-x
    # angle: discrimination
    role, build, word = RULE_CASES[case]
    ws = real.shop(tmp_path, role)
    files = build(ws)
    code, receipt, _, _ = real.shop_call(deployed, ws, role, files, monkeypatch, capsys)
    assert_refused(code, receipt, 4, word)

