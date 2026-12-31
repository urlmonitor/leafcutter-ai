"""
MODULE: unit_tests/ac_store/test_acs_1800f_3.py
GOAL: Red tests for ACS-1800f-3 - a parent that cannot be determined is reported as such, never as no parent.
    Fixtures: frozen real records ACD-1401 (bare id, no level, no parent) and ACS-1100a-4-i with no
    ACS-1100a-4 file (LF and CRLF); real command via subprocess.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800f_support import CHILD_ID, ENDINGS, PARENT_ID, run_cmd, set_args  # noqa: E402
from _ac_record_support import STORE_REL, frozen, variant  # noqa: E402


def _one(tmp_path, ac_id, ending):
    root = tmp_path / "repo"
    path = root / "docs" / "acceptance-criteria" / STORE_REL[ac_id]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(variant(frozen(ac_id), ending))
    return root


@pytest.mark.parametrize("ending", ENDINGS)
def test_bare_id_record_change_still_lands_without_a_parent(tmp_path, ending):
    # covers: ACS-1800f-3
    # angle: reachability
    """AC-1: the real command lands a change (priority) on ACD-1401 and the answer carries a parent object."""
    root = _one(tmp_path, "ACD-1401", ending)
    # The frozen real ACD-1401 already has readiness reviewed (reviewed would answer already_set) and
    # approved needs a person's approval; priority medium -> high is the field change that lands on those bytes.
    proc, answer = run_cmd(root, set_args("ACD-1401", "priority", "high"))
    assert proc.returncode == 0, (proc.returncode, answer)
    assert answer["outcome"] == "landed", answer
    assert isinstance(answer.get("parent"), dict), f"the landed answer names no parent object: {answer}"


@pytest.mark.parametrize("ending", ENDINGS)
def test_bare_id_without_level_is_not_determinable_with_the_stated_reason(tmp_path, ending):
    # covers: ACS-1800f-3
    # angle: discrimination
    """AC-2: ACD-1401's parent is not_determinable, the reason says the id yields no parent and the record is not top-level.

    Wrong version caught: treat a None derivation below L0 as top_level.
    """
    root = _one(tmp_path, "ACD-1401", ending)
    _, answer = run_cmd(root, set_args("ACD-1401", "priority", "high"))
    assert answer["outcome"] == "landed", answer
    parent = answer.get("parent") or {}
    assert parent.get("outcome") == "not_determinable", answer
    reason = parent.get("reason") or ""
    assert "yields no parent" in reason, parent
    assert "top-level" in reason and "does not declare itself" in reason, parent
    assert answer["stage"] == [f"docs/acceptance-criteria/{STORE_REL['ACD-1401']}"], answer


@pytest.mark.parametrize("ending", ENDINGS)
def test_derived_parent_with_no_record_is_not_determinable_naming_it(tmp_path, ending):
    # covers: ACS-1800f-3
    # angle: criterion
    """AC-3: with ACS-1100a-4-i and no ACS-1100a-4 file the change lands; parent not_determinable, reason names ACS-1100a-4 has no record."""
    root = _one(tmp_path, CHILD_ID, ending)
    _, answer = run_cmd(root, set_args(CHILD_ID, "work_status", "in_progress"))
    assert answer["outcome"] == "landed", answer
    parent = answer.get("parent") or {}
    assert parent.get("outcome") == "not_determinable", answer
    reason = parent.get("reason") or ""
    assert PARENT_ID in reason and "no record" in reason, parent
