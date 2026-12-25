"""DK-700a-5-x, review findings on the product-truth authors and the classifier: what the
stored product-truth decides, and what a refused run may touch."""

from __future__ import annotations

import json
import shutil

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_real as real
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.planning_roles._planning_run import (
    assert_completed, assert_refused,
)

PLANT = 'import pathlib\npathlib.Path("PWNED.txt").write_text("ran")\n'
DATASET_FILE = f"mock-data/{st.DATASET}.mock.json"
STORED_FLOW = f"docs/product-truth/flows/{checks.flow()['id']}.flow.json"
STORED_SCREEN = f"docs/product-truth/mockups/plant-shop/{st.SCREEN}.mockup.json"


def refused(code, receipt, *words):
    assert_refused(code, receipt, 4, *words)


def with_classification(ws, **changes):
    st.put(ws / st.CLASSIFICATION, json.dumps({**st.classification(), **changes}))


def stored_flow(ws, **changes) -> dict:
    data = {**checks.flow(), **changes}
    st.put(ws / STORED_FLOW, json.dumps(data))
    return data


def flow_run(deployed, ws, data, monkeypatch, capsys, **kwargs):
    return real.shop_call(deployed, ws, st.FLOW, {checks.FLOW_PATH: json.dumps(data)},
                          monkeypatch, capsys, **kwargs)


def test_a_refused_flow_with_a_model_contract_runs_no_workspace_code(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.FLOW)
    # The folder that holds the install is the consumer's own workspace.
    owner = deployed.parent
    planted = [owner / name / "__init__.py" for name in ("kernel", "knowledge")]
    data = checks.flow()
    data["contract_definitions"] = {"task": {"model": "task_input"}}
    data["steps"][0]["io_contracts"] = real.wire("task")
    # Refused: the runtime model has no such field.
    data["steps"][0]["io_contracts"]["consumes"][0]["fields"][0]["path"] = "/no_such_field"
    try:
        for path in planted:
            st.put(path, PLANT)
        code, receipt, calls, _ = flow_run(deployed, ws, data, monkeypatch, capsys)
    finally:
        for path in planted:
            shutil.rmtree(path.parent, ignore_errors=True)
    assert calls, receipt
    refused(code, receipt, "unknown field path")
    ran = [*ws.rglob("PWNED.txt"), *owner.rglob("PWNED.txt")]
    for path in ran:
        path.unlink()
    assert ran == [], "the validator imported code from the workspace"
    assert "No module named" not in receipt["error"]


@pytest.mark.parametrize("decision, extends", [
    ("create", None), ("extend", "plant-shop/notify"),
])
def test_the_stored_datasets_decide_what_is_extended(
    deployed, tmp_path, monkeypatch, capsys, decision, extends,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.MOCK_DATA)
    with_classification(ws, decision=decision, extends=extends)
    code, receipt, _, _ = real.shop_call(
        deployed, ws, st.MOCK_DATA, checks.good_files(ws, st.MOCK_DATA), monkeypatch, capsys)
    assert_completed(code, receipt)


def test_a_stored_flow_is_not_created_again(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.FLOW)
    stored_flow(ws)
    with_classification(ws, decision="create", extends=None)
    code, receipt, _, _ = flow_run(deployed, ws, checks.flow(), monkeypatch, capsys)
    refused(code, receipt, "create")


def test_an_extended_flow_keeps_its_stored_steps(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.FLOW)
    data = checks.flow()
    data["steps"].append({**data["steps"][0], "id": "second-step", "order": 2})
    data["acceptance_scenarios"].append(
        {**data["acceptance_scenarios"][0], "for": "second-step"})
    stored_flow(ws, steps=data["steps"], acceptance_scenarios=data["acceptance_scenarios"])
    with_classification(ws, extends="plant-shop/notify")
    code, receipt, _, _ = flow_run(deployed, ws, checks.flow(), monkeypatch, capsys)
    refused(code, receipt, "stored step")


def test_a_changed_approved_flow_does_not_stay_approved(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.FLOW)
    before = stored_flow(ws, readiness="approved")
    with_classification(ws, extends=before["id"])
    after = {**before, "summary": "Changed.", "version": 2}
    code, receipt, _, _ = flow_run(deployed, ws, after, monkeypatch, capsys)
    refused(code, receipt, "approved")


def screen_files(name: str, html_text: str | None = None, **values) -> dict[str, str]:
    data = {**st.mockup(st.SCREEN), **values}
    return {f"mockups/plant-shop/{name}.mockup.json": json.dumps(data),
            f"mockups/plant-shop/{data['renders']}": html_text or st.screen_html()}


def test_a_stored_screen_may_be_proposed_under_a_create_classification(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: criterion
    ws = real.shop(tmp_path, st.MOCKUP)
    with_classification(ws, decision="create", extends=None)
    files = screen_files(st.SCREEN, "<!doctype html>\n<h1>Snake Plant, again</h1>\n", version=2)
    code, receipt, _, _ = real.shop_call(deployed, ws, st.MOCKUP, files, monkeypatch, capsys)
    assert_completed(code, receipt)


@pytest.mark.parametrize("name, values, word", [
    ("second", {"id": "plant-shop/second", "renders": "second.html"}, "screen"),
    ("second", {"id": "plant-shop/second", "screen": "second"}, "rendering"),
    (st.SCREEN, {"readiness": "approved", "title": "Changed"}, "approved"),
])
def test_a_create_classification_takes_nothing_from_another_screen(
    deployed, tmp_path, monkeypatch, capsys, name, values, word,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.MOCKUP)
    if "readiness" in values:
        st.put(ws / STORED_SCREEN, json.dumps({**st.mockup(st.SCREEN), "readiness": "approved"}))
    with_classification(ws, decision="create", extends=None)
    code, receipt, _, _ = real.shop_call(
        deployed, ws, st.MOCKUP, screen_files(name, **values), monkeypatch, capsys)
    refused(code, receipt, word)


def test_only_a_stored_flow_that_was_shown_is_replaced(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.FLOW)
    stored_flow(ws)
    with_classification(ws)  # extends the dataset, so no stored flow is sent
    code, receipt, calls, _ = flow_run(
        deployed, ws, {**checks.flow(), "summary": "Replaced unseen."}, monkeypatch, capsys)
    assert real.sent(calls)["stored_flows"] == {}
    refused(code, receipt, "shown")


@pytest.mark.parametrize("field, before, after", [
    ("implements", ["PLT-100a-1"], None),
    ("implements", ["PLT-100a-1", "PLT-100a-2"], ["PLT-100a-1"]),
    ("impl_status", "done", None),
    ("impl_status", "done", "not_started"),
])
def test_an_extended_flow_keeps_a_steps_implementation(
    deployed, tmp_path, monkeypatch, capsys, field, before, after,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.FLOW)
    data = checks.flow()
    data["steps"][0][field] = before
    stored_flow(ws, steps=data["steps"])
    with_classification(ws, extends="plant-shop/notify")
    proposal = checks.flow()
    if after is not None:
        proposal["steps"][0][field] = after
    code, receipt, _, _ = flow_run(deployed, ws, proposal, monkeypatch, capsys)
    refused(code, receipt, field)


def test_a_date_written_as_a_key_is_read_not_a_crash(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.TRIAGE)
    path = ws / st.STORE / "PLT-100a.yaml"
    st.put(path, path.read_text(encoding="utf-8") + "notes:\n  2026-01-05: amended\n")
    code, receipt, _, _ = real.call(
        deployed, ws, st.TRIAGE, real.shop_inputs(ws, st.TRIAGE),
        json.dumps({"output": checks.good_decision(st.TRIAGE), "contents": {}}),
        monkeypatch, capsys)
    assert_completed(code, receipt)


def test_a_component_spelled_with_underscores_is_the_same_component(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.MOCK_DATA)
    with_classification(ws, component="ux_prototyping")
    code, receipt, _, _ = real.shop_call(
        deployed, ws, st.MOCK_DATA, checks.good_files(ws, st.MOCK_DATA), monkeypatch, capsys)
    assert_completed(code, receipt)


def test_underscores_do_not_hide_a_second_dataset(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.MOCK_DATA)
    with_classification(ws, component="ux_prototyping", decision="create", extends=None)
    second = {**st.dataset(), "id": "plant-shop/again", "component": "ux_prototyping",
              "readiness": "draft"}
    code, receipt, _, _ = real.shop_call(
        deployed, ws, st.MOCK_DATA,
        {"mock-data/plant-shop/again.mock.json": json.dumps(second)}, monkeypatch, capsys)
    refused(code, receipt, "canonical")


@pytest.mark.parametrize("supplied", [True, False])
def test_a_screen_without_records_needs_no_mock_data(
    deployed, tmp_path, monkeypatch, capsys, supplied,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.MOCKUP)
    with_classification(ws, outcome="mockup-only", dispatch=[st.MOCKUP], expected={
        "needs_flow": False, "needs_mock_data": False, "needs_mockup": True})
    data = st.mockup(checks.NEW_SCREEN)
    data.pop("mock_data_ref")
    data["entities"] = []
    inputs = real.shop_inputs(ws, st.MOCKUP)
    if not supplied:
        inputs.pop("mock_data")
    files = {f"mockups/plant-shop/{checks.NEW_SCREEN}.mockup.json": json.dumps(data),
             f"mockups/plant-shop/{data['renders']}": st.screen_html()}
    code, receipt, _, _ = real.shop_call(
        deployed, ws, st.MOCKUP, files, monkeypatch, capsys, inputs=inputs)
    assert_completed(code, receipt)
