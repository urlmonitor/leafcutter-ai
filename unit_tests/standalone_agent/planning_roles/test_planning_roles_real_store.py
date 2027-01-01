"""DK-700a-5-x: each planning role accepts a good answer over copies of this repository's own
store documents. One test per role; the flow author also over a code flow with no mock data."""

from __future__ import annotations

import json

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_real as real
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.planning_roles._planning_run import assert_completed, published


@pytest.fixture
def ws(tmp_path):
    return real.workspace(tmp_path)


def decision(payload: dict) -> str:
    return json.dumps({"output": payload, "contents": {}})


def test_ac_triage_over_stored_features(deployed, ws, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: criterion
    answer = {"route": "behavioral", "existing_acs": ["DK-700a"], "parent_l1_id": "DK-700a",
              "rationale": "Extends the standalone run.", "anomalies": []}
    code, receipt, calls, _ = real.call(
        deployed, ws, st.TRIAGE,
        {"request": real.KERNEL_REQUEST, "component": "decision-kernel"},
        decision(answer), monkeypatch, capsys)
    assert_completed(code, receipt)
    # Whole records several times the size of what the role compares are not sent.
    records = json.loads(calls[0]["input"])["records"]
    assert any(item["id"] == "DK-700a" and item["criteria"] for item in records)
    assert {name for item in records for name in item} == {
        "id", "title", "component", "level", "status", "criteria", "readiness"}


def test_pt_classifier_accepts_a_new_entity_named_in_anomalies(deployed, ws, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: criterion
    answer = {
        "request": real.SHOP_REQUEST,
        "expected": {"needs_flow": False, "needs_mock_data": True, "needs_mockup": False},
        "outcome": "mock-data-only", "reason": "A new record kind.", "builds_with": [],
        "component": real.UX, "entities": ["Wishlist"], "decision": "create", "extends": None,
        "dispatch": [st.MOCK_DATA], "anomalies": ["Wishlist is not in the entity registry."],
    }
    code, receipt, calls, _ = real.call(
        deployed, ws, st.CLASSIFIER, {"request": real.SHOP_REQUEST}, decision(answer),
        monkeypatch, capsys)
    assert_completed(code, receipt)
    index = json.loads(calls[0]["input"])["index"]
    assert index["artifacts"], "the stored artifacts did not reach the role"
    assert set(index) <= {"entity_registry", "by_component", "by_entity", "artifacts"}


def test_mock_data_author_grows_the_stored_catalog(deployed, ws, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: criterion
    data = real.catalog(ws)
    data["entities"]["Wishlist"] = {"fields": {"id": "string"}, "records": [{"id": "w-1"}]}
    data["version"] += 1
    code, receipt, _, err = real.call(
        deployed, ws, st.MOCK_DATA,
        real.upstream(ws, extends=real.CATALOG, entities=("Wishlist",),
                      anomalies=("Wishlist is new.",)),
        real.files_reply({f"mock-data/{real.CATALOG}.mock.json": json.dumps(data)}),
        monkeypatch, capsys)
    assert_completed(code, receipt)
    assert "Wishlist" in err


def test_mockup_author_extends_a_stored_screen(deployed, ws, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: criterion
    name = "fern-and-fig/plant-listing"
    screen = real.mockup(ws, name)
    screen.update(version=screen["version"] + 1, readiness="draft")
    contents = {
        f"mockups/{name}.mockup.json": json.dumps(screen),
        f"mockups/fern-and-fig/{screen['renders']}": "<!doctype html>\n<h1>Plants</h1>\n",
    }
    code, receipt, calls, _ = real.call(
        deployed, ws, st.MOCKUP,
        {**real.upstream(ws, extends=name), "mock_data": real.CATALOG},
        real.files_reply(contents), monkeypatch, capsys)
    assert_completed(code, receipt)
    evidence = calls[0]["input"]
    assert screen["title"] in evidence and "leafcutter-web/app/globals.css" in evidence


def test_flow_author_extends_a_stored_flow(deployed, ws, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: criterion
    screens = sorted({s["screen"] for s in real.flow(ws, real.TRACK)["steps"] if s.get("screen")})
    code, receipt, calls, _ = real.call(
        deployed, ws, st.FLOW,
        {**real.upstream(ws), "mock_data": real.CATALOG,
         "mockups": [f"fern-and-fig/{screen}" for screen in screens]},
        real.files_reply(real.flow_file(real.extended_track(ws))), monkeypatch, capsys)
    assert_completed(code, receipt)
    assert real.sent(calls)["stored_flows"][real.TRACK]["steps"]
    assert published(ws / "results") == [f"flows/{real.TRACK}.flow.json"]


def test_flow_author_extends_a_code_flow_without_mock_data(deployed, ws, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: criterion
    data = real.flow(ws, real.BUILD_PAIR)
    code, receipt, _, _ = real.call(
        deployed, ws, st.FLOW,
        real.upstream(ws, real.KERNEL_REQUEST, component="decision_kernel",
                      extends=real.BUILD_PAIR, entities=()),
        real.files_reply(real.flow_file(data)), monkeypatch, capsys)
    assert_completed(code, receipt)


def test_product_owner_adds_a_goal_and_a_feature(deployed, ws, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: criterion
    shared = {"component": "decision-kernel", "components": ["decision_kernel"],
              "status": "active", "readiness": "draft", "work_status": "todo",
              "priority": "medium", "origin_agent": "product-owner", "created": "2026-12-24",
              "criteria": "A person sees which role answered."}
    records = {
        "DK-9900.yaml": {"id": "DK-9900", "title": "Know who answered", "level": "L0",
                         "depends_on": [], "covered_by": ["DK-9900a"], **shared},
        "DK-9900a.yaml": {"id": "DK-9900a", "title": "The receipt names the role", "level": "L1",
                          "depends_on": ["DK-9900"], "documentation_triggers": [], **shared},
    }
    code, receipt, calls, _ = real.call(
        deployed, ws, st.OWNER,
        {"request": real.KERNEL_REQUEST, "component": "decision-kernel"},
        real.files_reply({name: real.dumped(data) for name, data in records.items()}),
        monkeypatch, capsys)
    assert_completed(code, receipt)
    assert {"vision", "roadmap"} <= set(real.sent(calls))


def test_it_po_enriches_a_stored_record_with_doc_links_and_null_contracts(
    deployed, ws, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: criterion
    record = real.enriched(ws)
    record["declared_files"] = [{"path": "scripts/ac_store/new_rule.py", "state": "to_be_created"}]
    code, receipt, calls, _ = real.call(
        deployed, ws, st.ITPO, {"handoff": real.handoff(ws, st.BA, [real.BA_RECORD])},
        checks.reply_text(ws, st.ITPO, (
            {"files": [f"{real.BA_ID}.yaml"]},
            {f"{real.BA_ID}.yaml": real.dumped(record)})),
        monkeypatch, capsys)
    assert_completed(code, receipt)
    assert any(agent["id"] == "python-coder" for agent in real.sent(calls)["agents"])


def test_test_designer_designs_over_the_enriched_record(deployed, ws, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: criterion
    record = real.enriched(ws)
    record["declared_files"] = [{"path": "config/ac_store_schema.json", "state": "existing"}]
    st.put(ws / real.BA_RECORD, real.dumped(record))
    st.put(ws / st.PRE_PASS, json.dumps(real_pre_pass(ws)))
    designed = {
        "id": real.BA_ID,
        "test_spec": [{"name": "test_schema_names_the_boundary", "target_dir": "unit_tests/ac/",
                       "framework": "pytest", "type": "unit", "angle": "criterion",
                       "proves_clause": "the outcome holds",
                       "code_file": "config/ac_store_schema.json"}],
        "test_design_opened_files": ["config/ac_store_schema.json"],
        "file_findings": [], "file_findings_opened_files": [],
    }
    code, receipt, _, _ = real.call(
        deployed, ws, st.DESIGNER,
        {"handoff": real.handoff(ws, st.ITPO, [real.BA_RECORD]), "pre_pass_report": st.PRE_PASS},
        json.dumps({"records": [designed]}), monkeypatch, capsys)
    assert_completed(code, receipt)


def real_pre_pass(ws) -> dict:
    """The repository's own pre-pass over the copied store."""
    import subprocess
    import sys

    run = subprocess.run(
        [sys.executable, str(st.ROOT / "scripts/ac_store/design_prepass.py"), "--ids", real.BA_ID,
         "--store-root", str(ws / real.AC), "--repo-root", str(ws)],
        capture_output=True, timeout=600)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)
