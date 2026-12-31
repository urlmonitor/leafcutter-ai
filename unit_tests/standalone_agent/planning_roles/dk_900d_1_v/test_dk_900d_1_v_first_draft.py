"""DK-900d-1-v: a product owner that answers as its role text and its step tell it to passes
the check of new drafts.

The check is called directly with the repository's requirement schema; the two run tests go
through the installed planning role with a fake Claude host. No model is called.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from kernel.standalone_agent.errors import OutputRejectedError
from kernel.standalone_agent.families.planning import records
from unit_tests.standalone_agent.planning_roles import _planning_real as real
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.planning_roles._planning_run import assert_completed, published

ROLE_TEXT = st.ROOT / "templates" / "agents" / "product-owner.md"
SCHEMA = st.ROOT / "config" / "ac_store_schema.json"
CONTRACT_FIELDS = ("delivers_to", "expects_from")


def role_examples() -> dict[str, str]:
    """Every example record of the role text, as the file an answer would hold it in."""
    text = ROLE_TEXT.read_text(encoding="utf-8")
    examples = {}
    for block in re.findall(r"^```yaml\n(.*?)^```", text, re.MULTILINE | re.DOTALL):
        found = re.search(r"^id:\s*(\S+)", block, re.MULTILINE)
        if found and re.search(r"^level:", block, re.MULTILINE):
            examples[f"{found.group(1)}.yaml"] = block
    return examples


def check(files: dict[str, str]) -> None:
    """The check of new drafts over an empty build-orchestration store."""
    admitted = SimpleNamespace(
        detail=SimpleNamespace(facts={
            "prefix": "BO", "ids": set(), "component": "build-orchestration", "levels": {}}),
        schemas={"ac-store": json.loads(SCHEMA.read_text(encoding="utf-8"))})
    records.check_features(admitted, files)


def drafts(**contracts: object) -> dict[str, str]:
    """An L0 and its L1, each carrying the two contract fields with the given values."""
    shared = {
        "title": "Know what your build is doing", "component": "build-orchestration",
        "components": ["build_orchestration"], "status": "active", "readiness": "draft",
        "work_status": "todo", "req_status": "draft", "criteria": "See every step.",
        "origin_agent": "product-owner", "created": "2026-12-29",
        **dict.fromkeys(CONTRACT_FIELDS), **contracts,
    }
    return records.dumped([
        {"id": "BO-100", "level": "L0", "depends_on": [], **shared},
        {"id": "BO-100a", "level": "L1", "depends_on": ["BO-100"], **shared},
    ])


def test_empty_contract_fields_are_accepted():
    # covers: DK-900d-1-v
    # angle: discrimination
    check(drafts())


@pytest.mark.parametrize("field", CONTRACT_FIELDS)
@pytest.mark.parametrize("value", [
    "The progress of a build.", {"agent": "python-coder", "contract": "The progress."},
    "", [], {}, False,
], ids=["text", "object", "empty-text", "empty-list", "empty-object", "false"])
def test_filled_contract_fields_are_refused(field, value):
    # covers: DK-900d-1-v
    # angle: discrimination
    with pytest.raises(OutputRejectedError) as refused:
        check(drafts(**{field: value}))
    assert f"fields a new draft may not set: {field}" in str(refused.value)


def test_every_example_record_of_the_role_text_passes_the_check():
    # covers: DK-900d-1-v
    # angle: discrimination
    examples = role_examples()
    levels = [yaml.safe_load(text)["level"] for text in examples.values()]
    assert levels.count("L0") >= 1 and levels.count("L1") >= 5, sorted(examples)
    check(examples)
    # The store check behind the role check requires a priority (check_po).
    assert [yaml.safe_load(text).get("priority") for text in examples.values()] == (
        ["medium"] * len(examples))


def shaped_as_the_examples() -> dict[str, str]:
    """The L0 and first L1 example of the role text, moved into the plant-shop component."""
    examples = role_examples()
    files = {}
    for name in ("BO-300.yaml", "BO-300a.yaml"):
        text = (examples[name].replace("BO-300", "PLT-200")
                .replace("component: build-orchestration", f"component: {st.COMPONENT}"))
        files[name.replace("BO-300", "PLT-200")] = text
    return files


def run_owner(deployed: Path, tmp_path: Path, files, monkeypatch, capsys):
    ws = real.shop(tmp_path, st.OWNER)
    code, receipt, calls, _ = real.shop_call(
        deployed, ws, st.OWNER, files, monkeypatch, capsys)
    return ws, code, receipt, calls


def test_the_product_owner_is_told_that_it_writes_l0_and_l1_only(
    deployed, tmp_path, monkeypatch, capsys,
):
    # covers: DK-900d-1-v
    # angle: criterion
    _, _, _, calls = run_owner(deployed, tmp_path, {}, monkeypatch, capsys)
    told = " ".join(calls[0]["system"].split()).casefold()
    for words in (
        "writes only l0 and l1", "l2 and below", "business analyst",
        "asks for a number of requirements", 'status to "active"',
        "covered_by names only records of this same answer", "an l1 leaves it empty here",
        "at most one l1", "in the anomalies", "leave documentation_triggers out",
        'priority to "medium"',
    ):
        assert words in told, words


def test_an_answer_like_the_refused_one_is_published(deployed, tmp_path, monkeypatch, capsys):
    # covers: DK-900d-1-v
    # angle: reachability
    files = shaped_as_the_examples()
    for text in files.values():
        data = yaml.safe_load(text)
        assert [data.get(field, "absent") for field in CONTRACT_FIELDS] == [None, None]
    ws, code, receipt, _ = run_owner(deployed, tmp_path, files, monkeypatch, capsys)
    assert_completed(code, receipt)
    assert set(files) <= set(published(ws / "results"))
