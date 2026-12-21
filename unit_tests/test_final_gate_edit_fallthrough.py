"""
Behavioral tests for Defect 1 (final-gate "edit" fallthrough) of plan-feature.js.

Split out of test_final_gate_and_commit_message.py (ACD-1300e-3) so that file stays within
its size ratchet; the test class is moved unchanged and shares that module's helpers.

AC reference: ACD-300g-3, ACD-300g-4
"""

from __future__ import annotations

import textwrap
import unittest

from _plan_feature_e2_runner import NodeScriptError
from test_final_gate_and_commit_message import (
    _PLAN_FEATURE_JS,
    _final_gate_resume_answer,
    _parse_run_output,
    _run_plan_feature,
)


class TestFinalGateEditFallthrough(unittest.TestCase):
    """
    Behavioral tests for Defect 1: a user who requests "edit" at the final gate
    a second time (retries exhausted) falls through to the approve branch.

    The approve branch sets readiness: approved and commits the AC output — all
    without the user's consent.

    These tests replay the control flow via a vm.Script sandbox and assert:
      - run() returns status 'error' (abort) not 'ok' (approve).
      - No commit call is made for the FINAL (IT-PO) stage output.
      - The result has no 'acs_approved' key.

    All tests are RED against the current broken code and GREEN after the fix.

    AC: ACD-300g-4 — no commit without explicit approval.
    """

    PLAN_FEATURE_PATH = _PLAN_FEATURE_JS

    def setUp(self) -> None:
        """Run the shared edit-exhaustion scenario once; every test below
        asserts on `self.run_result`/`self.side` from this single run."""
        try:
            self.run_result, self.side = self._run_with_edit_exhaustion()
        except NodeScriptError as exc:
            self.fail(f"Node.js failed unexpectedly: {exc}")

    def _run_with_edit_exhaustion(self) -> tuple[dict, dict]:
        """
        Run a technical pipeline (single it-po step → final gate) where the
        user answers "edit" at the final gate, causing retries to be
        exhausted on the second pass through the final-gate branch.

        ACD-2100c-1 note: resolveGate() no longer ever dispatches the
        "final-gate" agent() call this test used to answer directly (the
        "IT PO v3 has enriched" sentinel below) — that dispatch is still
        built for API-shape parity with the other four gates but is
        deliberately never invoked. The ONLY channel that can still resolve
        the gate is a genuine, person-attributed args.resume_answer.

        BO-2300d-1-iii: a person's resume answer now applies at most once per
        run, so one "edit" answer can no longer be replayed until the retry
        limit (that replay was the defect). The exhausted-retries branch is
        still reached the legitimate way: the person approves, but the
        stage's check keeps failing (the mocked design pre-pass never gives
        a readable report), so every pass is
        forced to an edit -- pass 1 increments editRetries and `continue`s,
        pass 2 re-presents final-gate, the forced edit recurs, and
        editRetries >= MAX_EDIT_RETRIES fires.

        Returns (run_result, side_channel).
        """
        resume_answer = _final_gate_resume_answer("approve")
        mock_js = textwrap.dedent("""
            async function mockAgent(call) {
                const agentType = call.agentType || '';
                const label = call.label || '';
                const instructions = (call.input && call.input.instructions) || '';

                globalThis.__capturedAllCalls.push({
                    agentType,
                    label,
                    instructionSnippet: instructions.slice(0, 80),
                });

                if (agentType === 'ac-triage') {
                    return { route: 'technical', existing_acs: [], parent_l1_id: null, rationale: 'test' };
                }
                if (agentType === 'it-po') {
                    return { status: 'ok', acs_written: ['ACD-EDIT-EXHAUSTED'] };
                }
                if (agentType === 'commit') {
                    globalThis.__capturedCommitCalls.push({ instructions });
                    return { status: 'committed', commit_answer: { status: 'committed', sha: 'abc1234' } };
                }

                // resolveGate() consults the durable pause record before
                // applying a validated, person-attributed resume_answer — on
                // BOTH passes through the while(!approved) loop.
                // ACD-1300e-3: the resume's peek and leftover-draft look-ups see pause_store.py's "no record" read output.
                if (label === 'peek-pause-record' || label === 'orphan-scan-pause-record') {
                    return { command: '(scripted)', exit_status: 0, stderr: '', stdout: JSON.stringify({ exists: false, stale: false, record: null }) };
                }
                if (label === 'read-pause-record') {
                    return { command: '(scripted)', exit_status: 0, stderr: '', stdout: JSON.stringify({ exists: true, stale: false }) };
                }
                // The test-design stage's check fails on every pass (its
                // pre-pass gives no readable report), so each approval is
                // forced to an edit until retries run out.
                if (label === 'design-prepass') {
                    return { output: '', exit_code: 1, stderr: 'pre-pass failed' };
                }

                return { status: 'ok' };
            }
        """)

        return _parse_run_output(_run_plan_feature(
            self.PLAN_FEATURE_PATH, mock_js,
            extra_args={"run_id": "test-run", "resume_answer": resume_answer},
        ))

    def test_exhausted_edit_at_final_gate_returns_error_status(self):
        """
        When the user's edit retries are exhausted at the final gate, run()
        MUST return status 'error' (abort), not status 'ok' (approve or defer).

        CURRENTLY FAILS: the `else if (finalAction === "approve" || finalAction === "edit")`
        condition on ~line 645 allows the second "edit" to fall through to the
        approve branch, which commits and returns status 'ok'.

        RED until the fix: drop `|| finalAction === "edit"` from the approve
        condition and add an explicit exhausted-retries abort branch.

        AC: ACD-300g-4 — workflow aborts without approval when retries exhausted.
        # covers: ACD-300c-3
        # covers: ACD-300g-4
        """
        self.assertEqual(
            self.run_result.get("status"),
            "error",
            msg=(
                "DEFECT: run() returned status='ok' after exhausted-edit at the "
                "final gate. The `|| finalAction === 'edit'` fallthrough allowed "
                "the approve path to run.\n"
                "Expected: status='error' (abort without commit).\n"
                f"Got: {self.run_result!r}"
            ),
        )

    def test_exhausted_edit_at_final_gate_does_not_commit_final_stage(self):
        """
        When the user's edit retries are exhausted at the final gate, run()
        MUST NOT dispatch the commit agent for the final (IT-PO) stage output.

        CURRENTLY FAILS: the fallthrough approve path calls commitStageOutput()
        for the final stage, committing unreviewed AC YAML files.

        RED until fix is applied.

        AC: ACD-300g-4 — draft ACs remain on disk uncommitted.
        # covers: ACD-300c-3
        # covers: ACD-300g-4

        The technical pipeline has only one stage (it-po -> final gate). With
        edit exhaustion, NO commit call should be made at all -- the defect
        causes commitStageOutput to be called; the fix aborts before it.
        """
        commit_calls = self.side.get("commitCalls", [])
        self.assertEqual(
            [", final" in c.get("instructions", "") for c in commit_calls],
            [False],  # only the auto-approved itpo commit (ACD-2500c-2)
            msg=(
                "DEFECT: commitStageOutput() was called despite edit retries being "
                "exhausted at the final gate. The `|| finalAction === 'edit'` "
                "fallthrough on ~line 645 is committing unreviewed ACs.\n"
                "Fix: remove `|| finalAction === 'edit'` from the approve condition "
                "and add an explicit abort branch.\n"
                f"Captured commit calls: {len(commit_calls)} (expected only itpo's)"
            ),
        )

    def test_exhausted_edit_at_final_gate_has_no_acs_approved(self):
        """
        When edit retries are exhausted at the final gate, the run() result
        MUST NOT contain an 'acs_approved' key (those ACs were not approved).

        CURRENTLY FAILS: the fallthrough approve path returns acs_approved in
        its result payload, falsely indicating the ACs were user-approved.

        RED until fix is applied.

        AC: ACD-300g-4 — readiness is NOT set to approved without user consent.
        # covers: ACD-300c-3
        # covers: ACD-300g-4
        """
        self.assertNotIn(
            "acs_approved",
            self.run_result,
            msg=(
                "DEFECT: run() returned an 'acs_approved' key after exhausted-edit "
                "at the final gate. This means the approve branch executed.\n"
                "Expected: no 'acs_approved' key in the abort result.\n"
                f"Got result keys: {list(self.run_result.keys())!r}"
            ),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
