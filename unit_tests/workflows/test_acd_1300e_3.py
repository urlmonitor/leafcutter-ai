"""
MODULE: test_acd_1300e_3
GOAL: Behavioural tests for ACD-1300e-3 -- recording and reading a pause never depends on an agent whose role
    excludes it: all seven pause-store steps (pause-persist, pause-persist-verify, peek-pause-record,
    read-pause-record, clear-pause-record, clear-pause-record-verify, orphan-scan-pause-record, retries included)
    go to ONE fixed command executor, shell-runner. Drives the REAL plan-feature.js through the E2 harness.
Red until plan-feature.js dispatches those steps to shell-runner and reads their shell-runner replies.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _acd_1300e3_support as s  # noqa: E402

class TestAcd1300e3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws = s.Workspace()
        cls.hop1 = s.go(cls.ws, s.pause_table())
        rec = s.present(s.pause_record())
        retry = {"read-pause-record": "no json here", "read-pause-record-retry-1": "still prose",
                 "read-pause-record-retry-2": rec}
        cls.hop2 = s.go(cls.ws, s.resume_table(s.pause_record(), **s.ORPHANS, **retry), s.approve())

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def _all_calls(self):
        return s.store_calls(self.hop1) + s.store_calls(self.hop2)

    def test_every_pause_record_op_dispatched_to_shell_runner(self):
        # covers: ACD-1300e-3
        # angle: discrimination
        """Every pause-record dispatch of a pause and a resume (leftover scan and retries included) has the one
        agentType shell-runner. Wrong versions caught: the clear in resolveGate still hard-codes worktree-agent; the
        retry attempts use another agentType; the fix reverted."""
        seen = {s.base_of(c) for c in self._all_calls()}
        self.assertEqual(seen, set(s.BASE_LABELS), "every one of the seven pause-record steps must be dispatched")
        labels = [str(c.label) for c in self._all_calls()]
        self.assertIn("read-pause-record-retry-1", labels, "the bounded re-attempt must be exercised")
        self.assertEqual({c.agent_type for c in self._all_calls()}, {s.EXECUTOR},
                         [(c.label, c.agent_type) for c in self._all_calls()])

    def test_no_pause_record_op_given_to_worktree_status_or_command_step_agent(self):
        # covers: ACD-1300e-3
        # angle: criterion
        """No dispatch whose command names pause_store.py goes to worktree-agent, status-checker or
        command-step-runner, and none escapes the labelled pause-record steps."""
        for result in (self.hop1, self.hop2):
            every = [c for c in result.agent_calls if "pause_store.py" in str(c.prompt)]
            self.assertTrue(every)
            self.assertEqual([], [(c.label, c.agent_type) for c in every if c.agent_type in s.WRONG_EXECUTORS])
            self.assertEqual([], [c.label for c in every if not s.is_store_label(c.label)])

    def test_headless_pause_ends_waiting_with_record_on_disk(self):
        # covers: ACD-1300e-3
        # angle: real_artifact
        """The persist command the run dispatched, run for real against the workspace holding the installed
        pause_store.py, writes paused_runs/<run_id>.json; the run itself ends paused_awaiting_input."""
        self.assertEqual(s.terminal(self.hop1)["status"], "paused_awaiting_input")
        persist = s.of(self.hop1, "pause-persist")
        self.assertEqual(len(persist), 1)
        proc = s.run_for_real(s.command_of(persist[0]), cwd=Path(self.ws.path).parent)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        self.assertTrue(self.ws.record_file().is_file(), "no record on disk after the real persist command")

    def test_resume_reads_record_from_relayed_stdout_and_applies_answer(self):
        # covers: ACD-1300e-3
        # angle: seam
        """A follow-up with the person's answer gets its record only from the stdout string of a shell-runner reply,
        applies the answer (the stage commit follows) and dispatches the clear."""
        result = s.go(self.ws, s.resume_table(s.pause_record()), s.approve())
        status = (result.result or {}).get("status")
        self.assertNotIn(status, ("nothing_to_resume", "pause_record_unreadable", "unresumable_stale"), result.result)
        labels = s.names(result)
        self.assertIn("clear-pause-record", labels)
        self.assertIn("commit-stage-output", labels[labels.index("clear-pause-record"):], "the answer must be applied after the clear")
        self.assertEqual({c.agent_type for c in s.of(result, "clear-pause-record")}, {s.EXECUTOR})

    def test_worktree_agent_refusal_symptom_does_not_recur(self):
        # covers: ACD-1300e-3
        # angle: discrimination
        """The 2026-10-15/16 condition: worktree-agent refuses pause-record work while shell-runner runs. A headless
        gate must still end paused_awaiting_input, the resume must still find its record, and no pause-record
        dispatch may reach worktree-agent (the harness cannot refuse by agent type, so the dispatch record is the
        proof). Wrong version caught: the pause write still dispatched to worktree-agent."""
        self.assertEqual(s.terminal(self.hop1)["status"], "paused_awaiting_input")
        self.assertNotEqual((self.hop2.result or {}).get("status"), "pause_record_unreadable", self.hop2.result)
        self.assertEqual([], [(c.label, c.agent_type) for c in self._all_calls() if c.agent_type == "worktree-agent"])
        self.assertEqual([], [c.label for c in s.of(self.hop1, "pause-persist") if c.agent_type != s.EXECUTOR])

    def test_bo_2300a_1_ii_pin_asserts_shell_runner_for_pause_store_dispatches(self):
        # covers: ACD-1300e-3
        # angle: criterion
        """The superseded pin unit_tests/workflows/test_bo_2300a_1_ii.py is amended in the same change: it requires
        shell-runner for the pause-store labels, keeps the status-checker exclusion, and passes against the code."""
        import test_bo_2300a_1_ii as pin
        self.assertEqual(pin._REQUIRED_AGENT_TYPE, "shell-runner")
        self.assertEqual(pin._FORBIDDEN_AGENT_TYPE, "status-checker")
        pin.test_pause_store_and_script_resolution_dispatch_to_shell_permitted_agent()
        pin.test_status_checker_scope_refusal_no_longer_reachable_on_pause()

    def test_pause_is_reachable_through_the_workflow_entry(self):
        # covers: ACD-1300e-3
        # angle: reachability
        """plan-feature.js started through the E2 harness with args.workspace (no verdict) and no person attached runs
        the real pause path to paused_awaiting_input, with pause-persist on shell-runner and the result consumed."""
        out = s.terminal(self.hop1)
        self.assertEqual((out["status"], out["gate_id"]), ("paused_awaiting_input", s.GATE))
        persist = s.of(self.hop1, "pause-persist")
        self.assertEqual([c.agent_type for c in persist], [s.EXECUTOR])
        names = s.names(self.hop1)
        self.assertLess(names.index("pause-persist"), names.index("pause-persist-verify"))


if __name__ == "__main__":
    unittest.main()
