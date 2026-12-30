"""DK-700a-5-x, review findings on the three roles that propose requirement records: which
fields each may write, what passes through and which claims need proof."""

from __future__ import annotations

import json

import pytest
import yaml

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_real as real
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.planning_roles._planning_run import (
    assert_completed, assert_refused,
)

A, B = st.L2_IDS
CODE = "src/shop/availability.py"


def records(ws, role, edit=None) -> dict[str, str]:
    proposed = checks.proposed_records(ws, role)
    if edit:
        edit(proposed[f"{A}.yaml"])
    return {name: real.dumped(data) for name, data in proposed.items()}


def run(deployed, ws, role, files, monkeypatch, capsys, **kwargs):
    return real.shop_call(deployed, ws, role, files, monkeypatch, capsys, **kwargs)


def change_stored(ws, **values):
    st.write_record(ws, {**st.stored(ws, A), **values})


def repin(ws, role):
    """The handoff and pre-pass again, after the stored records changed."""
    if role == st.DESIGNER:
        st._put_pre_pass(ws)
    st.put(ws / "assignment.json", json.dumps(st.assignment(ws, role)))


def test_it_po_updates_its_own_stored_fields(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.ITPO)
    change_stored(ws, delivers_to=None, assigned_agent="test-writer", estimated_complexity="L")
    files = records(ws, st.ITPO, lambda d: d.update(
        delivers_to={"agent": "test-writer", "contract": "The answer."}))
    code, receipt, _, _ = run(deployed, ws, st.ITPO, files, monkeypatch, capsys)
    assert_completed(code, receipt)


@pytest.mark.parametrize("field, value", [
    ("implements_pattern", "other-pattern"), ("title", "Another title"),
])
def test_it_po_changes_no_frozen_field(deployed, tmp_path, monkeypatch, capsys, field, value):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.ITPO)
    change_stored(ws, implements_pattern="stored-pattern")
    files = records(ws, st.ITPO, lambda d: d.update({field: value}))
    code, receipt, _, _ = run(deployed, ws, st.ITPO, files, monkeypatch, capsys)
    assert_refused(code, receipt, 4, field)


@pytest.mark.parametrize("rationale, expected", [("The deliverable is prose.", 0), (None, 4)])
def test_a_test_free_record_states_why(
    deployed, tmp_path, monkeypatch, capsys, rationale, expected,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.ITPO)

    def edit(data):
        data["test_required"] = False
        data.pop("test_intent")
        if rationale:
            data["test_rationale"] = rationale

    code, receipt, _, _ = run(
        deployed, ws, st.ITPO, records(ws, st.ITPO, edit), monkeypatch, capsys)
    assert code == expected, receipt
    if expected:
        assert "test_rationale" in receipt["error"]


def test_splitting_a_record_is_named_as_not_supported(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.ITPO)
    files = records(ws, st.ITPO)
    files[f"{A}-i.yaml"] = files[f"{A}.yaml"].replace(f"id: {A}", f"id: {A}-i")
    code, receipt, _, _ = run(deployed, ws, st.ITPO, files, monkeypatch, capsys)
    assert_refused(code, receipt, 4, "splitting a record is not supported")


def test_an_approved_record_is_named_as_not_supported(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.ITPO)
    change_stored(ws, readiness="approved")
    repin(ws, st.ITPO)
    code, receipt, calls, _ = run(deployed, ws, st.ITPO, {}, monkeypatch, capsys)
    assert calls == []
    assert_refused(code, receipt, 2, "approved record is not supported")


def test_a_findings_decision_is_named_as_not_supported(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.DESIGNER)
    finding = {"file": CODE, "verdict": "describes, does not implement", "line_range": "1-2",
               "found_in": None, "reason": "It only returns a constant.",
               "decision": {"choice": "assignment stands", "reason": "Fine.", "by": "it-po"}}
    files = records(ws, st.DESIGNER, lambda d: d.update(
        file_findings=[finding], file_findings_opened_files=[CODE]))
    code, receipt, _, _ = run(deployed, ws, st.DESIGNER, files, monkeypatch, capsys)
    assert_refused(code, receipt, 4, "'decision' was unexpected")


@pytest.mark.parametrize("change, word", [
    ({"test_spec.convention_test_file": "unit_tests/never/test_seen.py"}, "convention_test_file"),
    ({"test_spec.target_dir": "../../etc/"}, "target_dir"),
    ({"file_findings": [{"file": "src/ghost.py", "verdict": "consistent", "reason": "r",
                         "decision": None}],
      "file_findings_opened_files": ["src/ghost.py"]}, "ghost"),
])
def test_the_designer_claims_nothing_it_did_not_open(
    deployed, tmp_path, monkeypatch, capsys, change, word,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.DESIGNER)

    def edit(data):
        for key, value in change.items():
            if key.startswith("test_spec."):
                data["test_spec"][0][key.split(".")[1]] = value
            else:
                data[key] = value

    code, receipt, _, _ = run(
        deployed, ws, st.DESIGNER, records(ws, st.DESIGNER, edit), monkeypatch, capsys)
    assert_refused(code, receipt, 4, word)


def test_a_test_free_record_in_the_batch_passes_unchanged(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.DESIGNER)
    free = st.stored(ws, B)
    free.update(test_required=False, test_rationale="Prose.")
    for key in ("test_intent", "declared_files"):
        free.pop(key)
    st.write_record(ws, free)
    repin(ws, st.DESIGNER)
    files = records(ws, st.DESIGNER)
    files[f"{B}.yaml"] = real.dumped(st.stored(ws, B))
    code, receipt, _, _ = run(deployed, ws, st.DESIGNER, files, monkeypatch, capsys)
    assert_completed(code, receipt)


@pytest.mark.parametrize("marked, expected", [(True, 0), (False, 4)])
def test_the_designer_fills_the_reference_file_of_a_marked_record(
    deployed, tmp_path, monkeypatch, capsys, marked, expected,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.DESIGNER)
    st.put(ws / "src/shop/price.py", "def price():\n    return 1\n")
    extra = {"it_requirements": {
        "config_schema_fragment": {"type": "string"}, "n_location_rule": "1",
        "required_skills": ["python-coder"], "post_write_commands": []}}
    change_stored(ws, **extra, **({"hold_reason": "reference file pending"} if marked else {}))
    repin(ws, st.DESIGNER)

    def edit(data):
        data.pop("hold_reason", None)
        data["it_requirements"] = {**data["it_requirements"],
                                   "reference_file_path": "src/shop/price.py"}

    code, receipt, _, _ = run(
        deployed, ws, st.DESIGNER, records(ws, st.DESIGNER, edit), monkeypatch, capsys)
    assert code == expected, receipt
    if expected == 0:
        written = [yaml.safe_load(path.read_text(encoding="utf-8"))
                   for path in (ws / "results").glob("*.yaml")]
        filled = [data for data in written if "it_requirements" in data
                  and "reference_file_path" in data["it_requirements"]]
        assert [data["it_requirements"] for data in filled] == [
            {**extra["it_requirements"], "reference_file_path": "src/shop/price.py"}]
        assert all("hold_reason" not in data for data in written), "the marker is not cleared"


def test_the_designer_is_sent_only_the_tests_that_concern_the_record(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.DESIGNER)
    st.put(ws / "unit_tests/shop/test_availability.py", "from shop import availability\n")
    st.put(ws / "unit_tests/shop/test_unrelated.py", "def test_other():\n    pass\n")
    st.put(ws / "unit_tests/shop/test_huge.py", "# availability\n" + "x = 1\n" * 200_000)
    repin(ws, st.DESIGNER)
    code, receipt, calls, _ = run(
        deployed, ws, st.DESIGNER, records(ws, st.DESIGNER), monkeypatch, capsys)
    assert_completed(code, receipt)
    files = real.sent(calls)["files"]
    assert "unit_tests/shop/test_availability.py" in files
    assert "unit_tests/shop/test_unrelated.py" not in files
    assert sum(map(len, files.values())) <= 600_000


OWNER_CASES = {
    "an approved req_status": {"req_status": "approved"},
    "a named verifier": {"verified_by": ["x"]},
    "a high priority": {"priority": "high"},
    "a foreign child": {"covered_by": ["PLT-100"]},
    "claimed implementation": {"implemented_by": ["ticket-1"]},
}


@pytest.mark.parametrize("claim", OWNER_CASES)
def test_the_product_owner_sets_only_what_a_draft_may(
    deployed, tmp_path, monkeypatch, capsys, claim,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.OWNER)
    files = {
        name: real.dumped({**data, **(OWNER_CASES[claim] if name == "PLT-200.yaml" else {})})
        for name, data in checks.owner_records().items()}
    code, receipt, _, _ = run(deployed, ws, st.OWNER, files, monkeypatch, capsys)
    assert_refused(code, receipt, 4, *OWNER_CASES[claim])


def test_a_feature_hangs_under_the_goal_its_id_names(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.OWNER)
    feature = st.record("PLT-200a", "L1", "PLT-100", st.OWNER)
    files = {f"{feature['id']}.yaml": real.dumped(feature)}
    code, receipt, _, _ = run(deployed, ws, st.OWNER, files, monkeypatch, capsys)
    assert_refused(code, receipt, 4, "L0")


@pytest.mark.parametrize("values, word", [
    ({"implements": ["PLT-999-1"]}, "PLT-999-1"), ({"impl_status": "done"}, "impl_status"),
])
def test_a_flow_claims_no_unproven_implementation(
    deployed, tmp_path, monkeypatch, capsys, values, word,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.FLOW)
    data = checks.flow()
    data["steps"][0].update(values)
    code, receipt, _, _ = run(
        deployed, ws, st.FLOW, {checks.FLOW_PATH: json.dumps(data)}, monkeypatch, capsys)
    assert_refused(code, receipt, 4, word)


@pytest.mark.parametrize("values, word", [
    ({"renders": f"{st.SCREEN}.html"}, "rendering"), ({"screen": st.SCREEN}, "screen"),
])
def test_a_mockup_takes_no_rendering_or_screen_of_another(
    deployed, tmp_path, monkeypatch, capsys, values, word,
):
    # covers: DK-700a-5-x
    # angle: discrimination
    ws = real.shop(tmp_path, st.MOCKUP)
    data = {**st.mockup(checks.NEW_SCREEN), **values}
    files = {f"mockups/plant-shop/{checks.NEW_SCREEN}.mockup.json": json.dumps(data),
             f"mockups/plant-shop/{data['renders']}": st.screen_html()}
    code, receipt, _, _ = run(deployed, ws, st.MOCKUP, files, monkeypatch, capsys)
    assert_refused(code, receipt, 4, word)
