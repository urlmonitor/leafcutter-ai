"""
MODULE: unit_tests/workflows/test_bo_3200c_2_i_finalize_merge_gate.py
GOAL: RED tests for BO-3200c-2-i -- finalize-feature.js merges to main only on the PERSON's own
      answer (channel "person", this gate's id), reports a pause only when its record is confirmed
      written, and sends both pause-store dispatches to shell-runner.

Every test drives the REAL templates/workflows-js/finalize-feature.js top-level body in node through
the E2 harness (run_workflow_under_e2), through pre-flight and steps 1-3.5 to the Step 4 merge gate,
and asserts on which dispatches happened and on the terminal payload.

PINNED DISPATCH CONTRACT (the coder must meet it):
  read-pause-record, pause-persist (and any read-back such as pause-persist-verify): agentType
      "shell-runner"; the reply is the command-step-runner result
      {command, workspace, exit_status, stdout, stderr}, stdout being pause_store.py's printed JSON.
  headless gate with no person answer: the live "step-4-merge-gate" dispatch is never made (the
      closure gate's `async () => null` precedent), the record is written, then confirmed by evidence
      that a record for step-4-merge-gate exists, then {status: paused_awaiting_input, gate_id}.
  write failed / refused / result-less / unconfirmable: {status: "pause_persist_failed", gate_id:
      "step-4-merge-gate", ...}; never paused_awaiting_input; no merge.
  rejected answer (non-person channel / no channel / other gate): treated as no answer; the terminal
      payload records what arrived and that it was rejected (word "rejected" plus the gate id).
  person decline: {status: "halted", halted_at_step: 4, reason mentioning "declined"}.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_UNIT_TESTS_DIR = Path(__file__).resolve().parent.parent
for _p in (_UNIT_TESTS_DIR, _UNIT_TESTS_DIR / "workflows"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import _bo400e3_finalize_harness as H  # noqa: E402
from _bo2300_step35_replies import STEP35_RESPONSES  # noqa: E402
from _workflow_engine_harness import run_workflow_under_e2  # noqa: E402

BRANCH = "feature/test-bo3200c2i"
ROOT = "/tmp/test-wt"
GATE = "step-4-merge-gate"
RUN_ID = "finalize-bo3200c2i-20261025"
STORE_LABELS = ("read-pause-record", "pause-persist", "pause-persist-verify")


def _record(gate_id: str = GATE) -> dict:
    return {
        "run_id": RUN_ID, "gate_id": gate_id, "status": "paused_awaiting_input",
        "question": {"type": "single_choice", "gate_id": gate_id, "options": ["ok", "blocked"],
                     "prompt": "Merge PR #99 to main?"},
        "context": {"pr_number": 99, "branch": BRANCH},
    }


def _read_reply(exists: bool = True, gate_id: str = GATE) -> dict:
    body = {"exists": exists, "stale": False, "record": _record(gate_id) if exists else None}
    return H.runner_reply(body, "pause_store.py read")


def _write_ok() -> dict:
    return H.runner_reply({"ok": True, "path": ".leafcutter/paused_runs/" + RUN_ID + ".json"}, "pause_store.py write")


def _person(action: str = "ok") -> dict:
    return {"gate_id": GATE, "type": "single_choice", "action": action, "channel": "person"}


def _run(*, answer=None, extra=None, run_id=RUN_ID):
    responses = {**H.base_responses(BRANCH, ROOT), **STEP35_RESPONSES,
                 "read-pause-record": _read_reply(), "pause-persist": _write_ok(),
                 "pause-persist-verify": _read_reply(), **(extra or {})}
    args = {"run_id": run_id}
    if answer is not None:
        args["resume_answer"] = answer
    result = run_workflow_under_e2(H.FINALIZE_JS, timeout=H.TIMEOUT, label_responses=responses, args=args)
    assert result.error == "", f"harness error: {result.error}"
    return result


def _status(result) -> str:
    return str((result.result or {}).get("status"))


def _norm(text) -> str:
    return str(text).lower().replace("_", " ").replace("-", " ")


def _assert_paused_without_merge(result):
    assert H.calls(result, H.MERGE) == [], f"merged: {H.labels(result)}"
    assert _status(result) == "paused_awaiting_input", result.result
    assert (result.result or {}).get("gate_id") == GATE, result.result
    # the gate was really reached and really persisted (otherwise 'no merge' proves nothing)
    assert len(H.calls(result, "pause-persist")) == 1, H.labels(result)


def test_person_proceed_answer_merges_pr():
    # covers: BO-3200c-2-i
    # angle: criterion
    """A person-channel answer for step-4-merge-gate, validated against the pause record, merges."""
    result = _run(answer=_person("ok"))
    assert len(H.calls(result, H.MERGE)) == 1, H.labels(result)
    assert H.calls(result, "pause-persist") == [], "a settled gate paused again"
    assert _status(result) != "paused_awaiting_input", result.result


def test_live_agent_ok_reply_never_merges_and_pauses():
    # covers: BO-3200c-2-i
    # angle: discrimination
    """No resume answer; a stubbed agent replies status ok to the gate: no merge, paused, no choice recorded.
    Catches: still reading the live reply as ok; filtering content while leaving the dispatch able to settle;
    recording the agent reply as the person's choice."""
    agent_yes = {"status": "ok", "action": "ok", "choice": "ok", "answer": "yes"}
    result = _run(extra={GATE: agent_yes})
    _assert_paused_without_merge(result)
    assert H.calls(result, GATE) == [], "a live agent dispatch can still reach the merge gate's settle path"
    persist = H.prompt_of(H.calls(result, "pause-persist")[0])
    record = H._walk_record(persist)
    for key in ("action", "choice", "answer", "channel", "resume_answer"):
        assert key not in record, f"agent reply recorded as the person's choice: {record}"


@pytest.mark.parametrize("case", ["agent_channel", "no_channel", "other_gate", "role_field_only"])
def test_non_person_or_mismatched_answer_treated_as_no_answer(case):
    # covers: BO-3200c-2-i
    # angle: discrimination
    """Each otherwise-valid ok answer is treated as no answer: no merge, paused at the gate, rejection reported.
    Catches: channel checked only when present; any non-empty channel accepted; gate_id ignored;
    provenance inferred from a role/author field."""
    answers = {
        "agent_channel": {**_person(), "channel": "agent"},
        "no_channel": {k: v for k, v in _person().items() if k != "channel"},
        "other_gate": {**_person(), "gate_id": "step-3.5-closure-gate"},
        "role_field_only": {k: v for k, v in {**_person(), "role": "person", "author": "person"}.items()
                            if k != "channel"},
    }
    result = _run(answer=answers[case], extra={GATE: {"status": "ok"}})
    _assert_paused_without_merge(result)
    text = _norm(json.dumps(result.result, sort_keys=True))
    assert "rejected" in text, f"the rejected answer is not recorded in the output: {result.result}"
    assert _norm(GATE) in text, result.result


def test_person_decline_halts_distinct_from_pause():
    # covers: BO-3200c-2-i
    # angle: discrimination
    """A person-channel decline halts at step 4 reporting the decline, distinct from paused_awaiting_input.
    Catches: decline returning the pause outcome; decline read as unrecognised and merging; no distinguishing field."""
    result = _run(answer=_person("blocked"))
    assert H.calls(result, H.MERGE) == [], H.labels(result)
    payload = result.result or {}
    assert payload.get("status") == "halted", payload
    assert payload.get("halted_at_step") == 4, payload
    assert "declin" in _norm(payload.get("reason")), payload
    assert payload.get("status") != "paused_awaiting_input"


def test_pause_store_dispatches_go_to_shell_runner_not_status_checker():
    # covers: BO-3200c-2-i
    # angle: discrimination
    """Resume path (read-pause-record) and headless path (pause-persist) both use shell-runner; no
    pause_store.py command goes to status-checker. Catches: only one of the two moved."""
    resumed = _run(answer=_person("ok"))
    headless = _run()
    reads = H.calls(resumed, "read-pause-record")
    writes = H.calls(headless, "pause-persist")
    assert reads and writes, (H.labels(resumed), H.labels(headless))
    for call in reads + writes:
        assert call.agent_type == "shell-runner", f"{call.label} went to {call.agent_type}"
    for result in (resumed, headless):
        for call in result.agent_calls:
            if "pause_store.py" in H.prompt_of(call):
                assert call.agent_type == "shell-runner", f"{call.label} went to {call.agent_type}"


def test_confirmed_pause_write_reports_paused_awaiting_input():
    # covers: BO-3200c-2-i
    # angle: criterion
    """Headless run, write succeeds and the record is evidenced for this gate: paused_awaiting_input naming the gate."""
    result = _run()
    _assert_paused_without_merge(result)


@pytest.mark.parametrize("case", ["write_exit_1", "refused", "result_less", "no_evidence", "other_gate_evidence"])
def test_failed_pause_write_reports_pause_persist_failed(case):
    # covers: BO-3200c-2-i
    # angle: discrimination
    """A failing, refused, result-less or unconfirmable write yields a distinct pause-persist-failed outcome
    naming the gate, never paused_awaiting_input, and no merge.
    Catches: write awaited and ignored; success trusted without evidence the record exists for this gate;
    outcome without the gate."""
    failing = {"command": "pause_store.py write", "workspace": "", "exit_status": 1,
               "stdout": json.dumps({"ok": False, "error": "disk full"}), "stderr": "disk full"}
    extra = {
        "write_exit_1": {"pause-persist": failing, "pause-persist-verify": _read_reply(False),
                         "read-pause-record": _read_reply(False)},
        "refused": {"pause-persist": {"status": "declined", "message": "not permitted to run commands"},
                    "pause-persist-verify": _read_reply(False), "read-pause-record": _read_reply(False)},
        "result_less": {"pause-persist": None, "pause-persist-verify": None, "read-pause-record": None},
        "no_evidence": {"pause-persist": _write_ok(), "pause-persist-verify": _read_reply(False),
                        "read-pause-record": _read_reply(False)},
        "other_gate_evidence": {"pause-persist": _write_ok(),
                                "pause-persist-verify": _read_reply(True, "step-3.5-closure-gate"),
                                "read-pause-record": _read_reply(True, "step-3.5-closure-gate")},
    }[case]
    result = _run(extra=extra)
    assert H.calls(result, H.MERGE) == [], H.labels(result)
    payload = result.result or {}
    assert payload.get("status") != "paused_awaiting_input", payload
    assert _norm(payload.get("status")) == "pause persist failed", payload
    assert payload.get("gate_id") == GATE or GATE in json.dumps(payload), payload


def test_finalize_merge_gate_reachable_through_real_workflow_entry():
    # covers: BO-3200c-2-i
    # angle: reachability
    """Real finalize-feature.js body in a node subprocess, through pre-flight to step 4: an agent ok reply does
    not merge (and its result is consumed -- the run returns the pause), a person-channel answer does."""
    agent_run = _run(extra={GATE: {"status": "ok"}})
    labels = H.labels(agent_run)
    assert "workspace-ensure" in labels and "step-1-pr-probe" in labels, labels
    _assert_paused_without_merge(agent_run)
    person_run = _run(answer=_person("ok"), extra={GATE: {"status": "ok"}})
    assert len(H.calls(person_run, H.MERGE)) == 1, H.labels(person_run)
