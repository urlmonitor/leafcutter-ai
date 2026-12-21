"""
MODULE: test_bo_2300a_1_refusal_not_decision
GOAL: RED-baseline behavioral tests proving BO-2300a-1's own coverage does not
    test what the AC actually requires.

BACKGROUND (KI-ACD-005, docs/known-issues/ac-driven-dev.md; AC notes on
BO-2300a-1, reopened 2026-08-25): `resolveGate()` in
templates/workflows-js/plan-feature.js (line ~1577) treats ANY object carrying
a string `action` field returned from the LIVE gate dispatch as a genuine user
decision — including a well-formed REFUSAL from the `status-checker` agent the
gate is dispatched to. Because no human is ever attached to that dispatch when
running headless/background, a status-checker refusal such as:

    {"action": "cancel", "feedback": "This request is outside status-checker's
     defined scope ... Recommend routing this approval gate to the agent/role
     actually responsible for review ... not status-checker."}

is indistinguishable, in the current implementation, from a real user typing
"cancel". `pauseAtGate()` (line ~1582) — the correct response to "no reachable
human answerer" per this AC's own criteria ("the run does NOT cancel ... and
enters a paused state") — is reached ONLY when the live-gate reply is null or
not an object carrying a string action/choice. A well-formed refusal never
satisfies that condition, so it sails straight through as if approved by the
run's own author, and the pipeline reports success while discarding all
uncommitted work.

The existing covering test (test_paused_state_distinct_from_cancelled in
test_bo_2300_pause_resume.py) never feeds this shape — it only ever supplies
either NO gate response (headless/null, which correctly pauses) or an explicit
plain `{"action": "cancel"}` with no refusal language (modeling a genuine
user's own cancel choice). Neither exercises the actual defect: a REFUSAL,
which is what a real headless run receives from a status-checker dispatch.

TEST STRATEGY: drive the REAL JS engine via run_workflow_under_e2() exactly as
the existing BO-2300 suite does (see test_bo_2300_pause_resume.py). Verified
empirically (2026-08-26, this branch, HEAD) via ad-hoc harness runs before
writing these assertions:
  - Default headless run (no label response) reaches "final-gate" and
    dispatches "pause-persist" — the null-case control (§3), confirmed still
    correct today.
  - Feeding "final-gate" the KI-ACD-005-shaped refusal returns
    {"status": "ok", "message": "Pipeline cancelled at final gate (IT-PO). ...",
     ...} with ZERO "pause-persist" dispatches — the live defect (§1), RED.
  - Feeding "final-gate" a genuine, non-refusal "approve" answer dispatches
    "approval-apply" — the control proving a correct fix must not reject every
    live-gate answer (§2), confirmed still correct today.

TICKET: none (ad-hoc RED-baseline authoring task, worktree
test/red-baseline-falsified-acs). AC: BO-2300a-1 (work_status: todo).
"""

from __future__ import annotations

import sys
from pathlib import Path

# unit_tests/ must be on sys.path so _workflow_engine_harness is importable
# from this sub-package (unit_tests/workflows/), mirroring
# test_bo_2300_pause_resume.py's own sys.path setup.
_UNIT_TESTS_DIR = Path(__file__).resolve().parent.parent
if str(_UNIT_TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(_UNIT_TESTS_DIR))

from _pause_shell_reply import pause_reply  # noqa: E402  (ACD-1300e-3: shell-runner reply shape)
from _plan_feature_harness_defaults import approval_step_replies  # noqa: E402
from _workflow_engine_harness import HarnessResult, run_workflow_under_e2  # noqa: E402

_WORKTREE_ROOT = Path(__file__).resolve().parent.parent.parent
_PLAN_FEATURE_JS = _WORKTREE_ROOT / "templates" / "workflows-js" / "plan-feature.js"

_TIMEOUT = 30  # seconds; all agent() calls are synchronous mocks

# The real refusal payload a status-checker agent produces when handed a
# gate-approval role outside its charter. Verbatim in shape and register to
# the evidence quoted in KI-ACD-005 (docs/known-issues/ac-driven-dev.md:296-304,
# captured from run journal wf_1969bd0b-43f) — NOT a synthetic string invented
# for this test. This is a well-formed object: `action` is a real string in
# the gate's own valid-option enum, so resolveGate's current shape check
# ("typeof gateAnswer.action === 'string'") accepts it without reservation.
_STATUS_CHECKER_REFUSAL = {
    "action": "cancel",
    "feedback": (
        "This request is outside status-checker's defined scope (ticket-state "
        "verification and closing per docs/agents/conventions.md). "
        "status-checker has no defined process for reviewing or approving "
        "it-po's enriched acceptance criteria, and no ticket_path or sign-off "
        "context was provided for this dispatch. Recommend routing this "
        "approval gate to the agent/role actually responsible for final "
        "review of the authored ACs — not status-checker."
    ),
}

# A genuine, non-refusal decision. Originally used as a DIRECT live-gate
# reply (nothing in its shape structurally distinguished it from the refusal
# above; the only difference was that it was not refusal-shaped). Under
# ACD-2100c-1 that distinction is moot: resolveGate() no longer ever invokes
# the live-gate dispatch, so no reply delivered that way — refusal-shaped or
# not — is ever consulted. The value is retained and now delivered via
# args.resume_answer (the one channel ACD-2100c-1 leaves in place), by the
# rewritten control below.
_GENUINE_APPROVE_ANSWER = {"action": "approve", "priority": "high", "channel": "person"}


def _pause_calls(result: HarnessResult) -> list:
    """Return all agent() calls whose label is 'pause-persist'."""
    return [c for c in result.agent_calls if c.label == "pause-persist"]


# ---------------------------------------------------------------------------
# 1 — THE DEFECT: a well-formed refusal must not be accepted as a decision.
# ---------------------------------------------------------------------------


def test_ac1_status_checker_refusal_is_not_treated_as_user_decision():
    # covers: BO-2300a-1
    """
    AC-1 (BO-2300a-1): "the run does NOT cancel and does NOT discard the work
    completed so far, And the run enters a paused state ..." when it cannot
    obtain an immediate answer from a human.

    A status-checker refusal at the live gate IS exactly the "cannot obtain an
    immediate answer" case — no human is attached to that dispatch. The run
    must therefore pause (dispatch pause-persist) rather than resolve the
    refusal as if it were the user's own "cancel" choice.

    RED today: resolveGate()'s shape check (plan-feature.js ~1577-1579) treats
    any object with a string `action` as a valid decision, with no refusal
    detection. The refusal above is accepted verbatim, `pauseAtGate()` is
    never reached, and the workflow returns a cancelled-but-"status":"ok"
    result while discarding the run.
    """
    result = run_workflow_under_e2(
        _PLAN_FEATURE_JS,
        timeout=_TIMEOUT,
        label_responses={"final-gate": _STATUS_CHECKER_REFUSAL},
    )
    assert result.error == "", f"Harness error: {result.error}"

    pauses = _pause_calls(result)
    assert len(pauses) > 0, (
        "A status-checker REFUSAL at the live gate must be treated as 'no "
        "reachable human answerer' and pause the run (dispatch pause-persist), "
        "exactly like the headless/null case — never accepted as the user's own "
        "decision. Got ZERO pause-persist dispatches: the refusal was accepted "
        "as a real answer instead. "
        f"Dispatched labels: {[c.label for c in result.agent_calls]}. "
        f"Terminal result: {result.result!r}."
    )

    # Defense in depth: even setting the pause-dispatch question aside, the
    # run must never report a clean "ok" for a decision no human made.
    if result.result is not None and isinstance(result.result, dict):
        assert result.result.get("status") != "ok", (
            "A status-checker refusal must never resolve to a clean "
            f"'status: ok' outcome. Got: {result.result!r}"
        )


# ---------------------------------------------------------------------------
# 2 — CONTROL: a genuine, non-refusal answer must still be honoured.
# ---------------------------------------------------------------------------


def test_ac1_genuine_approve_answer_still_accepted():
    # covers: BO-2300a-1
    """
    Control case for AC-1 — SUPERSEDED MECHANISM, SAME PROTECTION
    (ACD-2100c-1, docs/acceptance-criteria/ac-driven-dev/
    ACD-2100-entry-point-unblocked/ACD-2100c-1.yaml). This test originally
    delivered `_GENUINE_APPROVE_ANSWER` as a DIRECT reply to the "final-gate"
    live dispatch, to prove a refusal-detection fix could not over-correct
    into rejecting every live-gate answer. ACD-2100c-1 closes that live
    channel entirely: `resolveGate()` (templates/workflows-js/plan-feature.js)
    no longer ever calls `liveGateFn`, for any gate, genuine reply or not —
    only `args.resume_answer` can resolve a gate now (see
    unit_tests/workflows/test_acd_2100c_1.py's own
    `test_run_does_not_advance_past_a_decision_point_before_an_answer_arrives`,
    which proves exactly this for "final-gate" among the other four). Feeding
    the old direct-label shape here would now just pause the run, which is
    not what this control exists to prove.

    What this control still protects, unchanged: a genuine, non-refusal
    decision arriving on the channel that DOES resolve a gate must still be
    honoured and must still advance the workflow (approval-apply dispatched;
    ACD-300c-4 replaced the apply-approval agent edit with the approval step)
    rather than being paused. Classified test_drift (Source-of-Truth
    Discipline Rule 1) — production is correct per ACD-2100c-1's own
    signed-off red_baseline; this test asserted the pre-ACD-2100c-1 contract.
    """
    approve_answer = {
        "gate_id": "final-gate",
        "type": "single_choice",
        **_GENUINE_APPROVE_ANSWER,
    }
    result = run_workflow_under_e2(
        _PLAN_FEATURE_JS,
        timeout=_TIMEOUT,
        label_responses={
            # ACD-1300e-3: peek and read both find the record of the gate being resumed (an unscripted peek is no longer waved through).
            "peek-pause-record": pause_reply({"exists": True, "stale": False, "record": {"gate_id": "final-gate"}}),
            "read-pause-record": pause_reply({"exists": True, "stale": False, "record": {"gate_id": "final-gate"}}),
            **approval_step_replies(),
        },
        args={"run_id": "test-bo2300a1-genuine-approve", "resume_answer": approve_answer},
    )
    assert result.error == "", f"Harness error: {result.error}"

    labels = [c.label for c in result.agent_calls]
    assert "approval-apply" in labels, (
        "A genuine, non-refusal approve answer delivered via args.resume_answer "
        f"must still advance the workflow to approval-apply. Got labels: {labels}"
    )

    # And it must NOT have been diverted into a pause (that would mean the
    # fix over-corrected into distrusting every resume-channel answer too).
    pauses = _pause_calls(result)
    assert len(pauses) == 0, (
        "A genuine approve answer delivered via args.resume_answer must not "
        f"be paused. Got {len(pauses)} pause-persist dispatch(es)."
    )


# ---------------------------------------------------------------------------
# 3 — Null-case control: already correct today (explicitly documented, not a
#     broken test — see the module docstring's TEST STRATEGY section).
# ---------------------------------------------------------------------------


def test_ac1_headless_null_reply_already_pauses():
    # covers: BO-2300a-1
    """
    Control case for AC-1's "no reachable human answerer" clause, restricted
    to the NULL/unparseable-reply shape (as opposed to the well-formed-refusal
    shape covered above). When the live gate dispatch returns no gate
    response at all (the harness default stub, which carries no `action` or
    `choice` field), resolveGate already correctly falls through to
    pauseAtGate() (plan-feature.js line ~1582) rather than treating the
    unparseable reply as a decision.

    EXPECTED TO PASS TODAY — this is deliberate, not an oversight. Per this
    task's own instructions: "cover the null case, which should already
    pass ... a test that passes here is evidence about the mitigation
    [committed for the null-reply path], not a broken test." Its purpose is
    to pin down that the EXISTING null-path behavior is not accidentally
    broken by a future fix to the refusal-shaped case above — a correct fix
    must add refusal detection WITHOUT touching this already-working branch.

    This deliberately does NOT assert on the exact terminal `status` string
    (e.g. "paused_awaiting_input" vs "pause_persist_failed") — that
    distinction belongs to a different, unrelated persist-verification
    concern (pauseAtGate's own write/read-back check) and is out of scope for
    this AC. The only property AC-1 requires here is: the run must not have
    resolved the null/unparseable reply as a cancel decision, which the
    presence of a pause-persist dispatch proves.
    """
    result = run_workflow_under_e2(
        _PLAN_FEATURE_JS,
        timeout=_TIMEOUT,
        label_responses={},  # no gate response at all — headless/null path
    )
    assert result.error == "", f"Harness error: {result.error}"

    pauses = _pause_calls(result)
    assert len(pauses) > 0, (
        "A headless run whose live gate returns no usable reply must pause "
        "(dispatch pause-persist), not resolve as a decision. "
        f"Dispatched labels: {[c.label for c in result.agent_calls]}"
    )
