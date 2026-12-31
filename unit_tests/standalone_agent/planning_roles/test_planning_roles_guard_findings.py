"""DK-700a-5-x, review findings on the run's guards: changed sources, paths a proposal or a
record names, unreadable replies and the time limit."""

from __future__ import annotations

import json

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_real as real
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.planning_roles._planning_run import (
    assert_refused, cli_run, published,
)

A = st.L2_IDS[0]
SECRET_TEXT = "hunter2-do-not-echo"


def nothing_written(ws):
    assert published(ws / "results") == []


def run(deployed, ws, role, monkeypatch, capsys, files=None, **kwargs):
    files = files or checks.good_files(ws, role)
    return real.shop_call(deployed, ws, role, files, monkeypatch, capsys, **kwargs)


def test_a_source_changed_during_the_call_stops_publication(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.ITPO)

    def change():
        st.write_record(ws, {**st.stored(ws, A), "readiness": "approved"})

    files = checks.good_files(ws, st.ITPO)
    code, receipt, _, _ = run(deployed, ws, st.ITPO, monkeypatch, capsys, files, during=change)
    assert_refused(code, receipt, 4, "changed during the run")
    nothing_written(ws)


def test_a_record_created_during_the_call_stops_publication(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.OWNER)

    def create():
        st.write_record(ws, st.record("PLT-200", "L0", None, st.OWNER))

    code, receipt, _, _ = run(deployed, ws, st.OWNER, monkeypatch, capsys, during=create)
    assert_refused(code, receipt, 4, "changed during the run")
    nothing_written(ws)


def test_a_contract_path_outside_the_grant_is_refused_unread(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.FLOW)
    st.put(ws / "reports/secret.json", json.dumps({"key": SECRET_TEXT}))
    data = checks.flow()
    data["contract_definitions"] = {"thing": {"schema": "config/thing.schema.json"}}
    data["steps"][0]["io_contracts"] = real.wire("thing")
    st.put(ws / "config/thing.schema.json", json.dumps({"$ref": SECRET_TEXT}))
    code, receipt, _, err = run(
        deployed, ws, st.FLOW, monkeypatch, capsys, {checks.FLOW_PATH: json.dumps(data)},
        roots=("docs", "upstream"))
    assert_refused(code, receipt, 4, "read roots")
    assert SECRET_TEXT not in receipt["error"] + err


def test_a_validator_message_echoes_no_file_content(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.FLOW)
    st.put(ws / "config/thing.schema.json", json.dumps({"$ref": SECRET_TEXT}))
    data = checks.flow()
    data["contract_definitions"] = {"thing": {"schema": "config/thing.schema.json"}}
    data["steps"][0]["io_contracts"] = real.wire("thing")
    code, receipt, _, err = run(
        deployed, ws, st.FLOW, monkeypatch, capsys, {checks.FLOW_PATH: json.dumps(data)},
        roots=(".",))
    assert_refused(code, receipt, 4, "contracts")
    assert SECRET_TEXT not in receipt["error"] + err


def test_secret_git_and_folder_paths_of_a_record_are_not_opened(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.DESIGNER)
    st.put(ws / ".env", f"KEY={SECRET_TEXT}\n")
    st.put(ws / ".git/config", f"token = {SECRET_TEXT}\n")
    declared = [{"path": path, "state": "existing"} for path in (
        ".env", ".git/config", "src/shop", "src/shop/availability.py")]
    st.write_record(ws, {**st.stored(ws, A), "declared_files": declared})
    st._put_pre_pass(ws)
    code, receipt, calls, _ = run(
        deployed, ws, st.DESIGNER, monkeypatch, capsys, roots=(".",))
    assert code == 0, receipt
    assert SECRET_TEXT not in calls[0]["input"]


def test_a_validator_that_crashes_after_the_answer_is_a_rejected_output(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.MOCK_DATA)
    data = st.dataset()
    data["entities"]["Plant"]["records"].append({"id": ["not", "a", "string"], "stock": "x"})
    code, receipt, _, _ = run(
        deployed, ws, st.MOCK_DATA, monkeypatch, capsys,
        {f"mock-data/{st.DATASET}.mock.json": json.dumps(data)})
    assert_refused(code, receipt, 4)
    assert "Traceback" not in receipt["error"]


@pytest.mark.parametrize("role", checks.yaml_roles())
def test_an_aliased_reply_is_refused(deployed, tmp_path, monkeypatch, capsys, role):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, role)
    files = checks.good_files(ws, role)
    name = next(iter(files))
    files[name] += "package_surface: &again\n  declared: false\ndelivers_to: *again\n"
    code, receipt, _, _ = run(deployed, ws, role, monkeypatch, capsys, files)
    assert_refused(code, receipt, 4, "alias")


@pytest.mark.parametrize("change, said", [
    ({"criteria": "Given x,\nThen y."}, "stored fields were changed: criteria"),
    ({"test_spec": []}, "fields this role may not write: test_spec"),
    ({"readiness": "approved"}, "readiness may only become reviewed"),
])
def test_the_planners_written_files_are_judged_whoever_wrote_them(
    deployed, tmp_path, monkeypatch, capsys, change, said,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    """Through the offline stand-in, which hands over files whatever form a live answer has."""
    from kernel.standalone_agent.families.planning import family

    ws = real.shop(tmp_path, st.ITPO)
    files = checks.good_files(ws, st.ITPO)
    name = f"{A}.yaml"
    files[name] = real.dumped({**checks.proposed_records(ws, st.ITPO)[name], **change})
    stage = family.STAGES["enrich"]._replace(stand_in=lambda case: files)
    monkeypatch.setitem(family.STAGES, "enrich", stage)
    code, receipt = cli_run(deployed, ws, st.ITPO, monkeypatch, capsys, provider="scripted")
    assert_refused(code, receipt, 4, said)
    nothing_written(ws)


def test_the_time_limit_is_checked_again_before_publishing(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    from kernel.standalone_agent.families.planning import family

    ws = real.shop(tmp_path, st.TRIAGE)
    monkeypatch.setattr(family, "monotonic", lambda: 10**12, raising=False)
    code, receipt, calls, _ = real.call(
        deployed, ws, st.TRIAGE, real.shop_inputs(ws, st.TRIAGE),
        json.dumps({"output": checks.good_decision(st.TRIAGE), "contents": {}}),
        monkeypatch, capsys)
    assert calls, receipt
    assert_refused(code, receipt, 4, "time limit")
    nothing_written(ws)


def test_a_stored_flow_edited_during_the_call_is_not_published_over(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.FLOW)
    stored = ws / "docs/product-truth/flows/plant-shop/notify.flow.json"
    st.put(stored, json.dumps(checks.flow()))
    st.put(ws / st.CLASSIFICATION, json.dumps(
        {**st.classification(), "extends": "plant-shop/notify"}))

    def edit():
        st.put(stored, json.dumps({**checks.flow(), "summary": "A person's edit."}))

    code, receipt, _, _ = run(deployed, ws, st.FLOW, monkeypatch, capsys, during=edit)
    assert_refused(code, receipt, 4, "changed during the run")
    nothing_written(ws)


@pytest.mark.parametrize("extends, readiness", [
    (f"plant-shop/{st.SCREEN}", "approved"), (st.DATASET, "draft"),
], ids=["rendering shown and read again by the check", "rendering not shown"])
def test_a_stored_rendering_edited_during_the_call_is_not_published_over(
    deployed, tmp_path, monkeypatch, capsys, extends, readiness,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.MOCKUP)
    base = ws / f"docs/product-truth/mockups/plant-shop/{st.SCREEN}"
    data = {**st.mockup(st.SCREEN), "readiness": readiness}
    st.put(base.with_suffix(".mockup.json"), json.dumps(data))
    st.put(ws / st.CLASSIFICATION, json.dumps({**st.classification(), "extends": extends}))
    edited = "<h1>A person's edit</h1>\n"
    files = {
        f"mockups/plant-shop/{st.SCREEN}.mockup.json": json.dumps(data),
        # An approved screen is accepted only with the rendering the store has at the check.
        f"mockups/plant-shop/{st.SCREEN}.html": edited,
    }
    code, receipt, _, _ = run(
        deployed, ws, st.MOCKUP, monkeypatch, capsys, files,
        during=lambda: st.put(base.with_suffix(".html"), edited))
    assert_refused(code, receipt, 4, "changed during the run")
    nothing_written(ws)


@pytest.mark.parametrize("content", [b"\x89PNG\r\n\x1a\n\x00\xff", b"\x00\x01\x00\x00font"],
                         ids=["logo", "font"])
def test_a_design_source_that_is_not_text_is_named_as_not_supplied(
    deployed, tmp_path, monkeypatch, capsys, content,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.MOCKUP)
    st.put(ws / "docs/ui-context.md", "---\nfonts: docs/brand/asset.bin\n---\n# UI\n")
    (ws / "docs/brand").mkdir(parents=True)
    (ws / "docs/brand/asset.bin").write_bytes(content)
    code, receipt, calls, _ = run(deployed, ws, st.MOCKUP, monkeypatch, capsys)
    assert code == 0, receipt
    assert real.sent(calls)["design_files_not_supplied"] == ["docs/brand/asset.bin"]
