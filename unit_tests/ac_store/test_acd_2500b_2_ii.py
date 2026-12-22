"""
MODULE: unit_tests/ac_store/test_acd_2500b_2_ii.py
COVERS: ACD-2500b-2-ii
GOAL: The approval step holds a reviewed leaf code record that carries no test contract at all
    (neither test_intent nor a non-empty test_spec) with the reason "missing test contract".
RED STATE: `_approval_holds.approval_hold_reason` returns None for such a record today (the only
    test hold, `_test_design_hold`, needs test_intent), so approve_acs.py approves it and
    check-ac-schema then refuses the commit. Tests 2 and 3 guard against an over-broad fix and
    may pass on the current code.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _acd_2500b_approval_fixtures import (  # noqa: E402
    PENDING,
    build,
    goal,
    holds_module,
    json_of,
    reviewed_intent,
    run_approve,
    valid_record,
)

MISSING = "missing test contract"


def _leaf_code(record_id: str, **overrides) -> dict:
    """A reviewed leaf code record with no test_intent and no test_spec."""
    fields = {"readiness": "reviewed", "change_target": "code", "level": "L2"}
    fields.update(overrides)
    return valid_record(record_id, **fields)


def test_leaf_code_record_without_contract_held_missing_test_contract(tmp_path):
    # covers: ACD-2500b-2-ii
    # angle: reachability
    """A reviewed leaf code record with no intent and no spec is held, directly and by the CLI."""
    holds = holds_module()
    for level in ("L2", "L3"):
        record = _leaf_code(f"ZZC-1a-{level}", level=level)
        assert "test_intent" not in record and not record.get("test_spec")
        assert holds.approval_hold_reason(record) == MISSING, (
            f"{level} leaf code record with no contract must be held as {MISSING!r}"
        )

    ids = ["ZZC-2a-1", "ZZC-2a-2"]
    store = build(tmp_path, [goal("ZZC-2", ids), *[_leaf_code(i) for i in ids]])
    run = run_approve(store, "--goal", "ZZC-2", "--json")
    report = json_of(run)
    held = {entry["id"]: entry["reason"] for entry in report["held"]}
    assert held == {i: MISSING for i in ids}, f"expected both held as {MISSING!r}: {report}"
    assert report["approved"] == [], report


def test_intent_without_design_still_test_design_pending():
    # covers: ACD-2500b-2-ii
    # angle: boundary
    """Test intent and no test_spec is still 'test design pending', never 'missing test contract'."""
    holds = holds_module()
    record = reviewed_intent("ZZC-3a-1", change_target="code")
    assert "test_spec" not in record
    assert holds.approval_hold_reason(record) == PENDING


def test_non_code_or_composite_record_not_held_for_contract():
    # covers: ACD-2500b-2-ii
    # angle: boundary
    """A docs leaf and an L1 record without test_spec are not held for a missing test contract."""
    holds = holds_module()
    docs_leaf = valid_record(
        "ZZC-4a-1",
        readiness="reviewed",
        change_target="docs",
        assigned_agent="documentation-expert",
    )
    composite = valid_record(
        "ZZC-4",
        readiness="reviewed",
        change_target="code",
        level="L1",
        covered_by=["ZZC-4a-1"],
    )
    assert holds.approval_hold_reason(docs_leaf) != MISSING
    assert holds.approval_hold_reason(composite) != MISSING
