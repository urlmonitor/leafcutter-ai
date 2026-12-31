"""
MODULE: unit_tests/ac_store/test_acs_1800f_2.py
GOAL: Red tests for ACS-1800f-2 - a change to a top-level record says plainly that it has no parent.
    Fixture: frozen real L0 record ACS-1800 (LF and CRLF) in a temporary store; real command via subprocess.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800f_support import ENDINGS, run_cmd, set_args  # noqa: E402
from _ac_record_support import STORE_REL, frozen, variant  # noqa: E402

FIXED_OUTCOMES = {"found", "top_level", "not_determinable"}


def _one(tmp_path, ac_id, ending):
    root = tmp_path / "repo"
    path = root / "docs" / "acceptance-criteria" / STORE_REL[ac_id]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(variant(frozen(ac_id), ending))
    return root


@pytest.mark.parametrize("ending", ENDINGS)
def test_cli_top_level_l0_record_change_lands(tmp_path, ending):
    # covers: ACS-1800f-2
    # angle: reachability
    """AC-1: the real command lands readiness reviewed on ACS-1800 and its answer carries a parent object."""
    root = _one(tmp_path, "ACS-1800", ending)
    proc, answer = run_cmd(root, set_args("ACS-1800", "readiness", "reviewed"))
    assert proc.returncode == 0, (proc.returncode, answer)
    assert answer["outcome"] == "landed", answer
    assert isinstance(answer.get("parent"), dict), f"the landed answer names no parent object: {answer}"


@pytest.mark.parametrize("ending", ENDINGS)
def test_l0_record_answers_parent_outcome_top_level(tmp_path, ending):
    # covers: ACS-1800f-2
    # angle: real_artifact
    """AC-2: answer.parent.outcome is top_level for the real L0 record with no explicit parent, with no id or path."""
    root = _one(tmp_path, "ACS-1800", ending)
    _, answer = run_cmd(root, set_args("ACS-1800", "readiness", "reviewed"))
    assert answer["outcome"] == "landed", answer
    parent = answer.get("parent") or {}
    assert parent.get("outcome") == "top_level", answer
    assert parent.get("id") is None and parent.get("path") is None, parent
    assert answer["stage"] == [f"docs/acceptance-criteria/{STORE_REL['ACS-1800']}"], answer


@pytest.mark.parametrize("ending", ENDINGS)
def test_top_level_outcome_differs_from_the_not_determinable_outcome(tmp_path, ending):
    # covers: ACS-1800f-2
    # angle: discrimination
    """AC-3: the top_level value and the not_determinable value (ACD-1401, same run) are unequal fixed strings.

    Wrong versions caught: report top_level whenever the derivation returns no parent; collapse not_determinable into top_level.
    """
    l0 = _one(tmp_path / "l0", "ACS-1800", ending)
    bare = _one(tmp_path / "bare", "ACD-1401", ending)
    _, top = run_cmd(l0, set_args("ACS-1800", "readiness", "reviewed"))
    # The frozen real ACD-1401 already has readiness reviewed (reviewed would answer already_set) and
    # approved needs a person's approval; priority medium -> high is the field change that lands on those bytes.
    _, undet = run_cmd(bare, set_args("ACD-1401", "priority", "high"))
    assert top["outcome"] == "landed" and undet["outcome"] == "landed", (top, undet)
    top_value = (top.get("parent") or {}).get("outcome")
    undet_value = (undet.get("parent") or {}).get("outcome")
    assert top_value == "top_level", top
    assert undet_value == "not_determinable", undet
    assert top_value != undet_value
    assert {top_value, undet_value} <= FIXED_OUTCOMES
