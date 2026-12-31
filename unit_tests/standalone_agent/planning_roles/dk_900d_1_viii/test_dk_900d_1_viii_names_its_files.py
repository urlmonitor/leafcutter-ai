"""DK-900d-1-viii: the planner's answer names the files of every record that changes files.

Every test goes through the installed technical planner with a fake Claude host.
"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from unit_tests.standalone_agent.planning_roles import _planning_checks as checks
from unit_tests.standalone_agent.planning_roles import _planning_real as real
from unit_tests.standalone_agent.planning_roles import _planning_store as st
from unit_tests.standalone_agent.planning_roles._planning_run import (
    assert_completed, assert_refused,
)

A, B = st.L2_IDS


def _answered(deployed: Any, base: Any, monkeypatch: Any, capsys: Any, **fields: Any) -> Any:
    """One run of the planner whose record A holds these fields; None leaves a field out."""
    ws = real.shop(base, st.ITPO)
    # The helper hands every record the same lists: copy them, so an edit reaches one record.
    proposed = {name: copy.deepcopy(data)
                for name, data in checks.proposed_records(ws, st.ITPO).items()}
    record = proposed[f"{A}.yaml"]
    record.update(fields)
    for name in [name for name, value in fields.items() if value is None]:
        del record[name]
    files = {name: real.dumped(data) for name, data in proposed.items()}
    code, receipt, _, _ = real.shop_call(deployed, ws, st.ITPO, files, monkeypatch, capsys)
    return code, receipt


@pytest.mark.parametrize("change", ["code", ["docs"], ["infrastructure", "prompt"], None], ids=str)
@pytest.mark.parametrize("files", [None, []], ids=["left out", "empty"])
def test_a_record_that_changes_files_and_names_none_is_refused(
        deployed, tmp_path, monkeypatch, capsys, change, files):
    # covers: DK-900d-1-viii
    # angle: criterion
    code, receipt = _answered(deployed, tmp_path, monkeypatch, capsys,
                              change_target=change, declared_files=files)

    assert_refused(code, receipt, 4, "declared_files")
    for words in (A, "file_proposals", "to_be_created"):
        assert words in receipt["error"], words
    assert B not in receipt["error"]


@pytest.mark.parametrize("path", ["src/shop/gone.py", "../outside.py"])
def test_a_file_declared_as_existing_that_is_not_there_is_refused(
        deployed, tmp_path, monkeypatch, capsys, path):
    # covers: DK-900d-1-viii
    # angle: failure
    (tmp_path / "outside.py").write_text("", encoding="utf-8")
    code, receipt = _answered(deployed, tmp_path, monkeypatch, capsys, declared_files=[
        {"path": "src/shop/availability.py", "state": "existing"},
        {"path": path, "state": "existing"}])

    assert_refused(code, receipt, 4, path)
    assert A in receipt["error"] and "to_be_created" in receipt["error"]
    assert "availability.py" not in receipt["error"]


@pytest.mark.parametrize("fields", [
    {"declared_files": [{"path": "src/shop/restock.py", "state": "to_be_created"}]},
    {"change_target": "infrastructure", "declared_files": None},
], ids=["a new file", "neither code nor documentation"])
def test_a_record_that_needs_no_further_file_is_taken(
        deployed, tmp_path, monkeypatch, capsys, fields):
    # covers: DK-900d-1-viii
    # angle: discrimination
    assert_completed(*_answered(deployed, tmp_path, monkeypatch, capsys, **fields))
