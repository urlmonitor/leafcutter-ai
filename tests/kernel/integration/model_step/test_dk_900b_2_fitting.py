"""
MODULE: tests.kernel.integration.model_step.test_dk_900b_2_fitting
GOAL: What is cut to make a prompt fit, or to keep it small, is cut by a fixed rule and named:
    full texts in a large review, L1 criteria for the product-owner; nothing a screen shows is
    lost to the flow author, and a text file marked -diff still reaches the reviewer.
BUSINESS CONTEXT: DK-900b-2 / DK-900b-2-i. An independent measurement found normal steps refused
    and a file that was neither sent nor listed.
ARCHITECTURE: Real admissions over a real install and real git work trees; only the offline
    author is observed.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kernel.standalone_agent import providers, runner
from kernel.standalone_agent.errors import ContextAllowanceExceeded
from kernel.standalone_agent.families.planning import authors
from unit_tests.standalone_agent.conftest import deployed  # noqa: F401  (fixture)
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.review_roles import _review_support as rv

BIG, SMALL = "src/shop/big.py", "src/shop/small.py"
MARKED = "src/shop/marked.py"


def _admit(install_root: Path, workspace: Path, fields: dict):
    return runner.admit_assignment(
        fields, workspace=workspace, install_root=install_root,
        output_dir=workspace / "results")


def _filler(token: str, lines: int) -> str:
    return "HEAD = 0\n" + "".join(f"{token}_{i:04d} = {i}\n" for i in range(lines))


def _large_review(install_root: Path, tmp_path: Path):
    """Two modified files, one much larger than the other; only their first line changed."""
    workspace = rv.make_workspace(
        tmp_path, extra_base={BIG: _filler("BIG", 1500), SMALL: _filler("SMALL", 100)})
    for path in (BIG, SMALL):
        text = (workspace / path).read_text(encoding="utf-8")
        st.put(workspace / path, text.replace("HEAD = 0", "HEAD = 1"))
    return _admit(install_root, workspace, rv.assignment(rv.REVIEWER))


def _full_count(admitted) -> int:
    inputs = runner._FAMILIES[admitted.profile.family].provider_inputs(admitted)
    text = providers._prompt_text(admitted.profile, inputs)
    return providers.count_context("scripted", text, overhead_tokens=0)[0]


@pytest.fixture
def seen(monkeypatch):
    """Every evidence the offline planning author was handed."""
    found: list[dict] = []
    real = authors.scripted

    def spy(profile, case):
        found.append(case.evidence)
        return real(profile, case)

    monkeypatch.setattr(authors, "scripted", spy)
    return found


def test_a_review_over_its_allowance_gets_the_largest_files_as_diff_only(
        tmp_path, deployed, seen):  # noqa: F811
    # covers: DK-900b-2
    # angle: criterion
    admitted = _large_review(deployed, tmp_path)
    allowance = providers.Allowance(_full_count(admitted) - 1_000, 0)

    candidate = runner.produce_candidate(admitted, "scripted", allowance)

    (sent,) = seen
    assert sent["files_diff_only"] == [BIG]
    assert SMALL in sent["files"] and BIG not in sent["files"]
    assert "+HEAD = 1" in sent["diff"] and f"b/{BIG}" in sent["diff"]
    assert candidate.result.diagnostics["precall_tokens"] <= allowance.allowance_tokens
    assert BIG in admitted.detail.evidence["files"]


def test_a_review_whose_diff_alone_is_too_large_is_refused(tmp_path, deployed, seen):  # noqa: F811
    # covers: DK-900b-2-i
    # angle: boundary
    admitted = _large_review(deployed, tmp_path)

    with pytest.raises(ContextAllowanceExceeded):
        runner.produce_candidate(admitted, "scripted", providers.Allowance(500, 0))

    assert seen == []


@pytest.mark.parametrize("attribute", ["-diff", "binary"])
def test_an_added_text_file_git_would_call_binary_is_in_the_review(
        tmp_path, deployed, attribute):  # noqa: F811
    # covers: DK-900b-2
    # angle: discrimination
    workspace = rv.make_workspace(
        tmp_path, extra_base={".gitattributes": f"{MARKED} {attribute}\n"})
    st.put(workspace / MARKED, "MARKED_TOKEN = 1\n")
    rv.git(workspace, "add", MARKED)

    case = _admit(deployed, workspace, rv.assignment(rv.REVIEWER)).detail

    assert "+MARKED_TOKEN = 1" in case.evidence["diff"]
    assert case.facts["diffs"][MARKED].lines == {1}


def test_flow_author_gets_the_records_of_entities_the_handed_screens_show(
        tmp_path, deployed):  # noqa: F811
    # covers: DK-900b-2
    # angle: discrimination
    data = st.dataset()
    data["entities"]["Supplier"] = {"fields": {"id": "string", "name": "string"},
                                    "records": [{"id": "acme", "name": "SUPPLIER-MARK"}]}
    screen = dict(st.mockup(st.SCREEN), entities=["Plant", "Supplier"])
    workspace = st.build_workspace(tmp_path, st.FLOW)
    truth = workspace / "docs/product-truth"
    st.put(truth / "mock-data/plant-shop/catalog.mock.json", json.dumps(data))
    st.put(truth / f"mockups/plant-shop/{st.SCREEN}.mockup.json", json.dumps(screen))

    case = _admit(deployed, workspace, st.assignment(workspace, st.FLOW)).detail

    assert case.evidence["dataset"]["entities"]["Supplier"] == data["entities"]["Supplier"]


def test_product_owner_gets_criteria_of_goals_only_and_is_told(tmp_path, deployed):  # noqa: F811
    # covers: DK-900b-2
    # angle: criterion
    workspace = st.build_workspace(tmp_path, st.OWNER)
    st.write_record(workspace, st.record(
        "PLT-100a", "L1", "PLT-100", st.OWNER, criteria="FEATURE-MARK", notes="HISTORY-MARK"))

    case = _admit(deployed, workspace, st.assignment(workspace, st.OWNER)).detail

    sent = {item["id"]: item for item in case.evidence["records"]}
    assert "criteria" in sent["PLT-100"] and "criteria" not in sent["PLT-100a"]
    assert sent["PLT-100a"]["title"]
    assert "FEATURE-MARK" not in json.dumps(case.evidence["records"])
    left = case.evidence["records_left_out"]
    assert "criteria of L1 records" in left and "notes" in left
