"""
MODULE: tests.kernel.integration.model_step.test_dk_900b_2_counting_and_trims
GOAL: The claude estimate does not undercount, and each role is sent what it reads and no more,
    with the rest named.
BUSINESS CONTEXT: DK-900b-2 / DK-900b-2-i. Two real calls started at 102,540 and 134,222 tokens;
    bytes/4 put their prompts at 65,138 and 69,322. Whole prompts must fit an allowance without
    anything a role needs being dropped without a word.
ARCHITECTURE: Counting is called directly (no provider starts). Trims are read off a real
    admission over a real install; the checks' own data must stay whole.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kernel.graphs import model_step_settings
from kernel.graphs.model_step_settings import load_step_settings
from kernel.standalone_agent import providers, runner
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.review_roles import _review_support as rv


def _admit(install_root: Path, workspace: Path, fields: dict):
    return runner.admit_assignment(
        fields, workspace=workspace, install_root=install_root,
        output_dir=workspace / "results").detail


def _planning(install_root: Path, tmp_path: Path, role: str, change=None):
    workspace = st.build_workspace(tmp_path, role)
    if change:
        change(workspace)
    return _admit(install_root, workspace, st.assignment(workspace, role))


@pytest.mark.parametrize(("prompt_bytes", "real_tokens"), [(260_551, 102_540), (277_285, 134_222)])
def test_claude_estimate_does_not_undercount_the_two_real_calls(prompt_bytes, real_tokens):
    # covers: DK-900b-2-i
    # angle: criterion
    overhead = load_step_settings("implement").overhead_tokens

    tokens, provenance = providers.count_context(
        "claude", "a" * prompt_bytes, overhead_tokens=overhead)

    assert overhead == 3_000
    assert tokens == (prompt_bytes + 1) // 2 + 3_000 >= real_tokens
    assert provenance == "estimated (bytes/2 + 3000 overhead)"


def test_scripted_count_is_unchanged():
    # covers: DK-900b-2
    # angle: criterion
    assert providers.count_context("scripted", "a" * 401, overhead_tokens=0) == (101, "estimated")


def test_product_owner_is_sent_the_fields_it_reads_of_every_record(tmp_path, deployed):  # noqa: F811
    # covers: DK-900b-2
    # angle: criterion
    def note(workspace):
        st.write_record(workspace, st.record(
            "PLT-100a", "L1", "PLT-100", st.OWNER, notes="HISTORY-MARK " * 50))

    case = _planning(deployed, tmp_path, st.OWNER, note)

    sent = {item["id"]: item for item in case.evidence["records"]}
    assert set(sent) == set(case.facts["levels"]) == {"PLT-100", "PLT-100a"}
    assert set(sent["PLT-100a"]) == {
        "id", "title", "component", "level", "status", "readiness", "depends_on"}
    assert "HISTORY-MARK" not in json.dumps(case.evidence["records"])
    assert case.evidence["records_fields"] == sorted({*sent["PLT-100a"], "criteria"})


def test_mock_data_author_gets_the_dataset_to_extend_whole_and_the_others_by_name(
        tmp_path, deployed):  # noqa: F811
    # covers: DK-900b-2
    # angle: criterion
    other = {"id": "plant-shop/orders", "component": st.COMPONENT, "status": "active",
             "readiness": "approved", "version": 1,
             "entities": {"Order": {"fields": {"id": "string"}, "records": [{"id": "ORDER-MARK"}]}}}

    def add(workspace):
        st.put(workspace / "docs/product-truth/mock-data/plant-shop/orders.mock.json",
               json.dumps(other))

    case = _planning(deployed, tmp_path, st.MOCK_DATA, add)

    assert case.evidence["datasets"] == {st.DATASET: st.dataset()}
    assert case.evidence["other_datasets"] == [
        {"id": "plant-shop/orders", "component": st.COMPONENT, "entities": ["Order"]}]
    assert "ORDER-MARK" not in json.dumps(case.evidence)
    assert set(case.facts["datasets"]) == {st.DATASET, "plant-shop/orders"}


def test_flow_author_gets_the_records_of_the_classified_entities_and_ids_of_the_rest(
        tmp_path, deployed):  # noqa: F811
    # covers: DK-900b-2
    # angle: criterion
    data = st.dataset()
    data["provenance"] = [{"action": "authored", "by": "PROVENANCE-MARK"}]
    data["entities"]["Supplier"] = {"fields": {"id": "string", "name": "string"},
                                    "records": [{"id": "acme", "name": "SUPPLIER-MARK"}]}

    def add(workspace):
        st.put(workspace / "docs/product-truth/mock-data/plant-shop/catalog.mock.json",
               json.dumps(data))

    case = _planning(deployed, tmp_path, st.FLOW, add)

    sent = case.evidence["dataset"]
    assert sent["entities"]["Plant"] == data["entities"]["Plant"]
    assert sent["entities"]["Supplier"] == {
        "fields": data["entities"]["Supplier"]["fields"], "record_ids": ["acme"]}
    assert "SUPPLIER-MARK" not in json.dumps(sent) and "PROVENANCE-MARK" not in json.dumps(sent)
    assert sent["not_sent"] == ["provenance", "records of Supplier (ids listed)"]
    assert case.facts["dataset"] == data


def test_reviewer_is_sent_a_new_files_text_once(tmp_path, deployed):  # noqa: F811
    # covers: DK-900b-2
    # angle: criterion
    workspace = rv.make_workspace(tmp_path)
    st.put(workspace / "src/shop/staged.py", "STAGED_TOKEN = 1\n")
    rv.git(workspace, "add", "src/shop/staged.py")

    case = _admit(deployed, workspace, rv.assignment(rv.REVIEWER))

    assert rv.TARGET in case.evidence["files"]
    for path, token in ((rv.NEW_FILE, "UNTRACKED_TOKEN"), ("src/shop/staged.py", "STAGED_TOKEN")):
        assert path in case.evidence["changed_files"] and path not in case.evidence["files"]
        assert json.dumps(case.evidence).count(token) == 1


def test_no_shipped_step_allowance_is_over_the_cap():
    # covers: DK-900b-2
    # angle: criterion
    steps = json.loads(Path(model_step_settings.__file__).with_name(
        "model_steps.json").read_text(encoding="utf-8"))["steps"]

    assert steps
    assert all(load_step_settings(step).allowance_tokens <= 120_000 for step in steps)
    assert load_step_settings("a_step_without_an_entry").allowance_tokens == 40_000
