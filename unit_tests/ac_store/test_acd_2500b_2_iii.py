"""
MODULE: unit_tests/ac_store/test_acd_2500b_2_iii.py
COVERS: ACD-2500b-2-iii
GOAL: `test_required: false` is no test contract for a leaf code record: the approval step holds it
    with "missing test contract" and the implementation-readiness gate reports the same reason, so
    neither releases a record that check-ac-schema (validate_test_contract) refuses once approved.
    A non-code leaf marked test-free is still accepted by both.
RED STATE: `_impl_readiness_gate._has_test_contract` counts `test_required: false` as a contract on
    every record, so approval_hold_reason returns None, approve_acs.py approves the record and the
    readiness gate reports nothing. Test 3 guards against an over-broad fix and passes today.
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _acd_2500b_approval_fixtures import (  # noqa: E402
    build,
    goal,
    holds_module,
    json_of,
    reviewed_no_tests,
    run_approve,
    valid_record,
)

MISSING = "missing test contract"


def _code_leaf_marked_test_free(record_id: str, **overrides) -> dict:
    """A reviewed leaf code record that says it needs no tests, with no test_intent or test_spec."""
    fields = {"readiness": "reviewed", "change_target": "code", "level": "L2", "test_required": False}
    fields.update(overrides)
    return valid_record(record_id, **fields)


def _readiness_gate():
    """Import scripts/ac_store/_impl_readiness_gate.py (path set by the approval fixtures)."""
    return importlib.import_module("_impl_readiness_gate")


def test_code_leaf_marked_test_free_held_at_approval(tmp_path):
    # covers: ACD-2500b-2-iii
    # angle: reachability
    """L2 and L3 code leaves with test_required false are held, directly and by the approval CLI."""
    holds = holds_module()
    for level in ("L2", "L3"):
        record = _code_leaf_marked_test_free(f"ZZT-1a-{level}", level=level)
        assert record["test_required"] is False and not record.get("test_spec")
        assert holds.approval_hold_reason(record) == MISSING, (
            f"{level} code leaf with test_required false must be held as {MISSING!r}"
        )

    ids = ["ZZT-2a-1", "ZZT-2a-2"]
    store = build(tmp_path, [goal("ZZT-2", ids), *[_code_leaf_marked_test_free(i) for i in ids]])
    report = json_of(run_approve(store, "--goal", "ZZT-2", "--json"))
    held = {entry["id"]: entry["reason"] for entry in report["held"]}
    assert held == {i: MISSING for i in ids}, f"expected both held as {MISSING!r}: {report}"
    assert report["approved"] == [], report
    assert all(store.read(i)["readiness"] == "reviewed" for i in ids)


def test_code_leaf_marked_test_free_not_implementation_ready():
    # covers: ACD-2500b-2-iii
    # angle: criterion
    """The readiness gate reports the same reason, so dispatch and approval agree."""
    gate = _readiness_gate()
    record = _code_leaf_marked_test_free("ZZT-3a-1")
    assert MISSING in gate.implementation_readiness_reasons(record), (
        gate.implementation_readiness_reasons(record)
    )
    agent_only = _code_leaf_marked_test_free("ZZT-3a-2", change_target="docs", assigned_agent="sql-coder")
    assert MISSING in gate.implementation_readiness_reasons(agent_only), (
        "a coder assigned_agent makes it a code leaf even with a docs change_target"
    )


def test_non_code_leaf_marked_test_free_still_accepted():
    # covers: ACD-2500b-2-iii
    # angle: boundary
    """A prompt leaf (llm-expert) and an L1 marked test-free are not held for a missing contract."""
    holds = holds_module()
    gate = _readiness_gate()
    prompt_leaf = reviewed_no_tests("ZZT-4a-1")
    composite = valid_record(
        "ZZT-4", readiness="reviewed", change_target="code", level="L1",
        covered_by=["ZZT-4a-1"], test_required=False,
    )
    assert holds.approval_hold_reason(prompt_leaf) is None
    assert MISSING not in gate.implementation_readiness_reasons(prompt_leaf)
    assert holds.approval_hold_reason(composite) != MISSING
    assert MISSING not in gate.implementation_readiness_reasons(composite)
