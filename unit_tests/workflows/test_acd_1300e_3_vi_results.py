"""
MODULE: test_acd_1300e_3_vi_results
GOAL: Behavioural tests for ACD-1300e-3-vi on the result shapes that drop the statement of an uncleared pause record.
    test_acd_1300e_3_vi.py covers a resume that pauses again later (a terminal gate status carries the note). The
    criteria say "the run's result states that run R's pause record was not cleared" for EVERY terminal result, so
    the statement must also reach: a 'cancel' answer at a mid gate, a final-gate approve that completes the pipeline
    ("Pipeline complete"), and a final-gate 'defer'. The clearing step `clear-pause-record` declines on every attempt
    (shell-runner decline shape) in each scenario.
Red until the not-cleared note reaches results whose status is not in TERMINAL_GATE_STATUSES.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
for _extra in ("unit_tests/workflows", "unit_tests/ac_driven_dev/test_design_stage"):
    sys.path.insert(0, str(REPO_ROOT / _extra))

import _acd_1300e3_support as s  # noqa: E402
import _approval_step_support as a  # noqa: E402
from _workflow_engine_harness import run_workflow_under_e2  # noqa: E402

AGENT = "shell-runner"
REASON = "REASON-7731 my role is limited to running one given command"
DECLINED = {"clear-pause-record": s.declined(REASON, AGENT)}


def _assert_states_not_cleared(result, gate: str, run_id: str, ws) -> None:
    assert s.of(result, "clear-pause-record"), "the clear was never attempted"
    text = json.dumps(result.result, ensure_ascii=False)
    low = text.lower()
    assert "not cleared" in low, f"no not-cleared statement in the result: {text[:700]}"
    for needle in ("clear-pause-record", AGENT, "reason-7731", f"{ws.store_posix}/{run_id}.json".lower(),
                   gate, "passed", "deleted", "nothing is waiting"):
        assert needle in low, f"{needle!r} missing from the result: {text[:700]}"
    flagged = any(k.lower() in ("cleared", "pause_cleared", "record_cleared") and v is True for k, v in _keys(result.result))
    assert not flagged and "cleared" not in low.replace("not cleared", ""), f"result reports the record cleared: {text[:500]}"


def _keys(value):
    if isinstance(value, dict):
        for k, v in value.items():
            yield k, v
            yield from _keys(v)
    elif isinstance(value, list):
        for v in value:
            yield from _keys(v)


def _mid_gate_run(action: str):
    ws = s.Workspace()
    answer = {"resume_answer": {"gate_id": s.GATE, "type": "single_choice", "action": action, "channel": "person"}}
    return ws, s.go(ws, s.resume_table(s.pause_record(), **DECLINED), answer)


def _final_gate_run(tmp_path, monkeypatch, action: str):
    a.route_approval_step(monkeypatch)
    dry, applied = a.step_replies(tmp_path)
    ws = s.Workspace()
    table = a.table(a.prepass_for(tmp_path, a.BATCH), a.BATCH, dry, applied, **DECLINED)
    args = ws.args(**a.resume(action, "high"))
    result = run_workflow_under_e2(s.PLAN_FEATURE_JS, label_responses=table, args=args, timeout=90)
    assert not result.error, result.error
    return ws, result, args["run_id"]


def test_declined_clear_then_cancel_at_mid_gate_states_record_not_cleared():
    # covers: ACD-1300e-3-vi
    # angle: discrimination
    """A person cancels at gate-ba while the clear is declined: the cancelled result states the record was not
    cleared. Wrong version caught: the note reaches only a result whose status is in TERMINAL_GATE_STATUSES."""
    ws, result = _mid_gate_run("cancel")
    try:
        assert s.terminal(result)["status"] == "cancelled", result.result
        assert s.of(result, "clear-pause-record"), "the clear was never attempted"
        _assert_states_not_cleared(result, s.GATE, s.RUN_ID, ws)
    finally:
        ws.cleanup()


def test_declined_clear_then_final_approve_completing_pipeline_states_record_not_cleared(tmp_path, monkeypatch):
    # covers: ACD-1300e-3-vi
    # angle: discrimination
    """A person approves at final-gate (the run completes: status ok, "/plan-feature complete") while the clear is declined: the
    completing result states the record was not cleared. Wrong version caught: the note reaches only a result whose
    status is in TERMINAL_GATE_STATUSES."""
    ws, result, run_id = _final_gate_run(tmp_path, monkeypatch, "approve")
    try:
        assert s.terminal(result)["status"] == "ok" and "/plan-feature complete" in json.dumps(result.result), result.result
        _assert_states_not_cleared(result, a.GATE, run_id, ws)
    finally:
        ws.cleanup()


def test_declined_clear_then_final_defer_states_record_not_cleared(tmp_path, monkeypatch):
    # covers: ACD-1300e-3-vi
    # angle: discrimination
    """A person defers at final-gate while the clear is declined: the deferred result states the record was not
    cleared. Wrong version caught: the note reaches only a result whose status is in TERMINAL_GATE_STATUSES."""
    ws, result, run_id = _final_gate_run(tmp_path, monkeypatch, "defer")
    try:
        assert "deferred" in json.dumps(result.result).lower(), result.result
        _assert_states_not_cleared(result, a.GATE, run_id, ws)
    finally:
        ws.cleanup()
