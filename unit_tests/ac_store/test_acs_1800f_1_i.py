"""
MODULE: unit_tests/ac_store/test_acs_1800f_1_i.py
GOAL: Red tests for ACS-1800f-1-i - an explicit parent field wins over the id-derived parent.
    Fixture: frozen real records KM-ADM-005 (explicit parent KM-ADM-100a; derived KM-ADM is no
    record) and KM-ADM-100a (LF and CRLF) in a temporary store; the real command is run as a subprocess.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ac_record_1800f_support import ENDINGS, run_cmd, set_args  # noqa: E402
from _ac_record_support import STORE_REL, frozen, variant  # noqa: E402

STORE_REL.setdefault("KM-ADM-005", "knowledge-management/KM-ADM-005.yaml")
STORE_REL.setdefault("KM-ADM-100a", "knowledge-management/KM-ADM-100a.yaml")


def _store(tmp_path, ending, with_parent):
    root = tmp_path / "repo"
    ids = ["KM-ADM-005"] + (["KM-ADM-100a"] if with_parent else [])
    for ac_id in ids:
        path = root / "docs" / "acceptance-criteria" / STORE_REL[ac_id]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(variant(frozen(ac_id), ending))
    return root


@pytest.mark.parametrize("ending", ENDINGS)
def test_explicit_parent_field_wins_over_the_derived_id_for_km_adm_005(tmp_path, ending):
    # covers: ACS-1800f-1-i
    # angle: reachability
    """AC-1: the answer names the parent as found, id KM-ADM-100a, with its store-relative location.

    Wrong versions caught: revert the fix; ignore the explicit parent field and use the derived id.
    """
    root = _store(tmp_path, ending, with_parent=True)
    proc, answer = run_cmd(root, set_args("KM-ADM-005", "work_status", "in_progress"))
    assert proc.returncode == 0, (proc.returncode, answer)
    assert answer["outcome"] == "landed", answer
    parent = answer.get("parent") or {}
    assert parent.get("outcome") == "found", answer
    assert parent.get("id") == "KM-ADM-100a", parent
    assert parent.get("path") == STORE_REL["KM-ADM-100a"], parent
    assert answer.get("stage") and any(p.endswith("KM-ADM-100a.yaml") for p in answer["stage"]), answer


@pytest.mark.parametrize("ending", ENDINGS)
def test_missing_explicit_parent_record_is_not_determinable_naming_the_explicit_parent(tmp_path, ending):
    # covers: ACS-1800f-1-i
    # angle: discrimination
    """AC-2: without the KM-ADM-100a file the parent is not_determinable, the reason names KM-ADM-100a, the change lands.

    Wrong version caught: report found or top_level for a missing explicit parent.
    """
    root = _store(tmp_path, ending, with_parent=False)
    proc, answer = run_cmd(root, set_args("KM-ADM-005", "work_status", "in_progress"))
    assert answer["outcome"] == "landed", (proc.returncode, answer)
    parent = answer.get("parent") or {}
    assert parent.get("outcome") == "not_determinable", answer
    reason = parent.get("reason") or ""
    assert "KM-ADM-100a" in reason, parent
    assert "no record" in reason, parent
    assert parent.get("path") is None, parent


@pytest.mark.parametrize("ending", ENDINGS)
def test_answer_does_not_fall_back_to_the_derived_parent_km_adm(tmp_path, ending):
    # covers: ACS-1800f-1-i
    # angle: discrimination
    """AC-3: in the missing-parent run the parent id is not KM-ADM and the reason does not name KM-ADM as the parent.

    Wrong version caught: fall back to the derived id when the explicit parent has no record.
    """
    root = _store(tmp_path, ending, with_parent=False)
    _, answer = run_cmd(root, set_args("KM-ADM-005", "work_status", "in_progress"))
    assert answer["outcome"] == "landed", answer
    parent = answer.get("parent") or {}
    # Control: the answer carries a parent object at all, so the checks below cannot pass on a missing part.
    assert parent.get("outcome") == "not_determinable", answer
    assert parent.get("id") != "KM-ADM", parent
    reason = parent.get("reason") or ""
    assert "KM-ADM-100a" in reason, parent
    assert "KM-ADM " not in reason + " " and "parent KM-ADM'" not in reason, parent
    assert all(not p.endswith("/KM-ADM.yaml") for p in answer.get("stage") or []), answer
