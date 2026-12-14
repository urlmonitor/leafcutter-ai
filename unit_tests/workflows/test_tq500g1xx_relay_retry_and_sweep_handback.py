"""
MODULE: unit_tests/workflows/test_tq500g1xx_relay_retry_and_sweep_handback.py
GOAL: Tests for TQ-500g-1-xx (a command-step relay that brings back no readable answer is asked once more,
    then reported as a relay failure, never as a gate refusal) and TQ-500g-3-vii (finish stopping at the sweep on
    existing-test edits no list names hands those edits back to test-writer once, before any halt), in both
    twins: templates/workflows-js/build-feature.js and build-ticket.js.
BUSINESS CONTEXT: Found in the DIAGraph adopter, run wf_c290db75-e62. Tickets 08/10/11: the executor returned
    empty stdout for wrong_version_gate.py finish (exit 1, the gate's log on stderr), the twins parsed null and
    halted "finish step did not pass: null". Ticket 04: frontend-coder rewrote four existing tests after the
    test writer recorded an empty sweep list; finish stopped with "sweep list missing" and the ticket halted at
    the very end with nobody asked to record the sweep. The templates run under the E2 harness; assertions are
    on the recorded dispatches and the terminal payload.
"""

from __future__ import annotations

import sys
from pathlib import Path

_UNIT_TESTS_DIR = Path(__file__).resolve().parent.parent
if str(_UNIT_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_UNIT_TESTS_DIR))

import workflows._tq500g1v_fixtures as v  # noqa: E402
import workflows._tq500g1vi_fixtures as fx  # noqa: E402

GATE_LOG = "sweep list base 9a0a42d is not usable against a1ba635: git merge-base --is-ancestor failed"
EMPTY = {"exit_status": 1, "stdout": "", "stderr": GATE_LOG}
UNLISTED = [{"file": "site/components/ui/__tests__/Breadcrumbs.spec.tsx", "test": "renders a home step"}]


def _sweep_stop(reason: str = "sweep list missing", unlisted=UNLISTED) -> dict:
    sweep = {"passed": False, "applicable": True, "reason": reason, "unlisted": list(unlisted), "weakened": [],
             "loosened": [], "removed": [], "inconclusive": [], "error": None}
    return v.ran({"gate_passed": False, "stopped_at": "sweep", "sweep": sweep, "writer": None, "verdict": None}, 1)


def _handback(route) -> str:
    return route.label("sweep-handback")


def test_empty_relay_reply_is_retried_once_and_then_reported_as_relay_failure():
    # covers: TQ-500g-1-xx
    # angle: failure
    # must_catch: an empty executor reply read as the gate's refusal (halt "did not pass: null") without asking again
    # must_catch: a relay failure reported with no exit status or stderr, indistinguishable from a gate refusal
    for route in fx.ROUTES:
        # one lost reply, then the real answer: the ticket goes on to commit
        r = fx.run_route(route, fx.wv_replies(route, finish={"__sequence__": [EMPTY, v.finish_reply(v.verdict_f1())]}))
        assert len(fx.calls(r, route.finish)) == 2, f"{route.key}: finish not asked again: {fx.labels_of(r)}"
        assert fx.calls(r, fx.COMMIT), f"{route.key}: the second, readable answer was not used: {r.result}"
        assert (r.result or {}).get("gate") != "wrong_version_gate", f"{route.key}: halted although the retry answered: {r.result}"
        # lost twice: a relay failure, carrying what the executor did bring back
        r = fx.run_route(route, fx.wv_replies(route, finish=EMPTY))
        assert len(fx.calls(r, route.finish)) == 2, f"{route.key}: expected exactly one retry: {fx.labels_of(r)}"
        assert not fx.calls(r, fx.COMMIT), f"{route.key}: commit dispatched after a relay failure"
        out = r.result or {}
        assert out.get("status") == "blocked" and out.get("wrong_version_step") == "finish", f"{route.key}: {out}"
        assert out.get("wrong_version_relay_failure") is True, f"{route.key}: relay failure not marked: {out}"
        assert "relay failure" in out.get("message", "") and "did not pass" not in out.get("message", ""), f"{route.key}: {out.get('message')!r}"
        assert GATE_LOG in out.get("message", "") and out["wrong_version_detail"]["exit_status"] == 1, f"{route.key}: executor output lost: {out}"
        # control: a readable refusal is the gate's answer -- asked once, not marked as a relay failure
        refusal = v.finish_reply(v.verdict_f2())
        r = fx.run_route(route, fx.wv_replies(route, finish=refusal))
        assert len(fx.calls(r, route.finish)) == 1, f"{route.key}: a readable refusal was retried: {fx.labels_of(r)}"
        out = r.result or {}
        assert out.get("wrong_version_step") == "finish" and "wrong_version_relay_failure" not in out, f"{route.key}: {out}"
        assert "did not pass" in out.get("message", ""), f"{route.key}: {out.get('message')!r}"


def test_unlisted_existing_test_edits_are_handed_back_to_test_writer_before_any_halt():
    # covers: TQ-500g-3-vii
    # angle: criterion
    # must_catch: finish stopping on an unlisted edit to an existing test halts the ticket without asking test-writer to record the sweep
    # must_catch: finish not run again after test-writer recorded the sweep
    for route in fx.ROUTES:
        finish = {"__sequence__": [_sweep_stop(), v.finish_reply(v.verdict_f1())]}
        r = fx.run_route(route, {**fx.wv_replies(route, finish=finish), _handback(route): {"status": "ok", "message": "recorded"}})
        back = fx.calls(r, _handback(route))
        assert len(back) == 1, f"{route.key}: test-writer not handed the edits: {fx.labels_of(r)}"
        assert back[0].agent_type == "test-writer", f"{route.key}: handed to {back[0].agent_type!r}"
        assert UNLISTED[0]["file"] in back[0].prompt and fx.STEM in back[0].prompt, f"{route.key}: {back[0].prompt[:400]}"
        assert "ticket_path:" in back[0].prompt, f"{route.key}: no ticket_path handed over"
        assert fx.index_of(r, route.finish, 0) < fx.index_of(r, _handback(route)) < fx.index_of(r, route.finish, 1), fx.labels_of(r)
        assert fx.calls(r, fx.COMMIT) and (r.result or {}).get("gate") != "wrong_version_gate", f"{route.key}: {r.result}"
        # test-writer hands a weakening back: the ticket halts, naming the hand-back, and finish is not run again
        r = fx.run_route(route, {**fx.wv_replies(route, finish=_sweep_stop("unlisted")),
                                 _handback(route): {"status": "handoff", "message": "weakens an assertion", "handoff_target": "frontend-coder"}})
        out = r.result or {}
        assert len(fx.calls(r, route.finish)) == 1 and not fx.calls(r, fx.COMMIT), f"{route.key}: {fx.labels_of(r)}"
        assert out.get("wrong_version_step") == "sweep-handback", f"{route.key}: {out}"
        assert (out.get("wrong_version_sweep_handback") or {}).get("status") == "handoff", f"{route.key}: {out}"
        assert "test-writer" in out.get("message", ""), f"{route.key}: {out.get('message')!r}"
        # control: a weakened (not unlisted) sweep is never handed back -- it halts as before
        r = fx.run_route(route, {**fx.wv_replies(route, finish=_sweep_stop("weakened", unlisted=[])), _handback(route): {"status": "ok"}})
        assert not fx.calls(r, _handback(route)), f"{route.key}: a weakened sweep was handed back"
        assert (r.result or {}).get("wrong_version_step") == "finish", f"{route.key}: {r.result}"
