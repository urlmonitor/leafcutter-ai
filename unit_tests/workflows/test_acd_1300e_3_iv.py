"""
MODULE: test_acd_1300e_3_iv
GOAL: Behavioural tests for ACD-1300e-3-iv -- when a pause cannot be confirmed, the pause_persist_failed report shows
    what the write said next to what the read-back found. Four forms: the write reported success but no record was
    found; the write ran and failed (its error output quoted); the write was declined (decline and reason quoted, write
    not run, no claim about a read-back that was not sent); the write's reply was neither (quoted as received).
Every form names the run id and gate id, says the drafted criteria are on disk, not committed and unchanged, and that
the run cannot be resumed until a pause is recorded. The write is sent exactly once, to shell-runner.
Red until pauseAtGate() keeps the write's reply and builds the message from it.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _acd_1300e3_support as s  # noqa: E402

RUN = "acd1300e3iv-r"
UNREADABLE_VERIFY = {k: "no json, just prose" for k in (
    "pause-persist-verify", "pause-persist-verify-retry-1", "pause-persist-verify-retry-2")}
WRITE_OK_BUT_EMPTY = s.shell({"ok": True, "path": "x"})
WRITE_FAILED = s.shell("", 2, "OSError: [Errno 13] Permission denied: 'store/r.json'")
WRITE_DECLINED = s.declined("DECLINE-REASON-7731 writing a pause record is not a worktree action", "shell-runner")
WRITE_UNREADABLE = "Sure, I wrote the record for you. UNREADABLE-MARK-5520"


class TestUnconfirmedPause(unittest.TestCase):
    def _fail(self, write, verify=None, **over):
        ws = s.Workspace()
        self.addCleanup(ws.cleanup)
        table = {"pause-persist": write, "pause-persist-verify": s.ABSENT if verify is None else verify, **over}
        result = s.go(ws, s.pause_table(**table), {"run_id": RUN})
        return result, s.terminal(result)

    def _all_four(self):
        return {
            "success-no-record": self._fail(WRITE_OK_BUT_EMPTY),
            "write-failed": self._fail(WRITE_FAILED),
            "declined": self._fail(WRITE_DECLINED, UNREADABLE_VERIFY),
            "unreadable": self._fail(WRITE_UNREADABLE),
        }

    def test_report_quotes_write_reply_and_read_back_separately(self):
        # covers: ACD-1300e-3-iv
        # angle: criterion
        """The message quotes the write's outcome and output, bounded to 2 KB (a 5 KB stdout is cut to 2 KB), and states
        the read-back's result in a separate part."""
        _, out = self._fail(s.shell("A" * 5000, 3, "write stderr line"))
        self.assertEqual(out["status"], "pause_persist_failed")
        msg = out["message"]
        self.assertIn("A" * 2048, msg)
        self.assertNotIn("A" * 2049, msg, "the quoted output is bounded to 2 KB")
        self.assertRegex(msg, r"(?i)exit(?:\s+status)?\D{0,12}3")
        low = msg.lower()
        self.assertIn("read-back", low)
        self.assertLess(low.index("a" * 10), low.rindex("read-back"), "the write part comes before the read-back part")

    def test_write_success_but_no_record_names_that_cause_only(self):
        # covers: ACD-1300e-3-iv
        # angle: discrimination
        """Write exit_status 0 and a read-back finding no record: the message says the write reported success but no
        record was found, and does not say the store could not be written or a step was declined. Wrong versions
        caught: a store-write failure named whenever the read-back finds no record; the exit_status zero condition
        dropped (a failed write also says 'reported success'); the declined-reply condition dropped."""
        _, ok = self._fail(WRITE_OK_BUT_EMPTY)
        low = ok["message"].lower()
        self.assertIn("reported success", low)
        self.assertIn("no record was found", low)
        for wrong in ("could not be written", "store write failed", "declin", "outside"):
            self.assertNotIn(wrong, low)
        for label, write in (("failed write", WRITE_FAILED), ("declined write", WRITE_DECLINED)):
            _, other = self._fail(write)
            self.assertNotIn("reported success", other["message"].lower(), label)

    def test_message_names_run_gate_and_recovery_facts(self):
        # covers: ACD-1300e-3-iv
        # angle: criterion
        """Every one of the four forms names the run id and the gate id, says the drafted criteria are on disk, not
        committed and unchanged, and that the run cannot be resumed until a pause is recorded; status is
        pause_persist_failed."""
        for form, (_, out) in self._all_four().items():
            self.assertEqual(out["status"], "pause_persist_failed", form)
            low = out["message"].lower()
            for needle in (RUN, s.GATE, "on disk", "not committed", "unchanged", "cannot be resumed", "until a pause is recorded"):
                self.assertIn(needle, low, f"{form}: {needle!r}")

    def test_write_ran_and_failed_quotes_error_output(self):
        # covers: ACD-1300e-3-iv
        # angle: criterion
        """A write result with a non-zero exit_status and stderr yields a message quoting that stderr and saying the
        store write failed (not a decline)."""
        _, out = self._fail(WRITE_FAILED)
        low = out["message"].lower()
        self.assertIn("permission denied: 'store/r.json'", low)
        self.assertIn("store write", low)
        self.assertIn("failed", low)
        self.assertNotIn("declin", low)

    def test_declined_write_quotes_decline_and_claims_no_unsent_read_back(self):
        # covers: ACD-1300e-3-iv
        # angle: criterion
        """A decline reply (declined true, agent, reason, no exit_status) yields a message quoting the agent and
        reason and saying the write was not run; where the read-back reply cannot be read, the message claims no
        read-back result."""
        _, out = self._fail(WRITE_DECLINED, UNREADABLE_VERIFY)
        low = out["message"].lower()
        self.assertIn("decline-reason-7731", low)
        self.assertIn("shell-runner", low)
        self.assertIn("not run", low)
        for claim in ("no record was found", "no record exists", "absent"):
            self.assertNotIn(claim, low, "no read-back result may be claimed when none was read")

    def test_unreadable_write_reply_quoted_as_received(self):
        # covers: ACD-1300e-3-iv
        # angle: criterion
        """A reply that is neither a result nor a decline (prose, or a wrapped object) yields a message quoting it as
        received and saying it could not be read as a result."""
        for reply in (WRITE_UNREADABLE, {"result": {"exit_status": 0, "stdout": "{}"}, "note": "WRAPPED-MARK-8841"}):
            _, out = self._fail(reply)
            low = out["message"].lower()
            mark = "unreadable-mark-5520" if isinstance(reply, str) else "wrapped-mark-8841"
            self.assertIn(mark, low)
            self.assertIn("could not be read as a result", low)

    def test_write_is_not_sent_again_after_its_reply_is_reported(self):
        # covers: ACD-1300e-3-iv
        # angle: criterion
        """In every case exactly one pause-persist dispatch is made, to shell-runner, and no dispatch of the write
        command goes to any other agent."""
        for form, (result, _) in self._all_four().items():
            self.assertEqual([c.agent_type for c in s.of(result, "pause-persist")], [s.EXECUTOR], form)
            writes = [c for c in result.agent_calls if " write " in " ".join(s.command_lines(c))]
            self.assertEqual([(c.label, c.agent_type) for c in writes], [("pause-persist", s.EXECUTOR)], form)

    def test_dropped_write_reply_symptom_does_not_recur(self):
        # covers: ACD-1300e-3-iv
        # angle: discrimination
        """The 2026-10-25 shape: a decline whose reason appears only in the reply must appear in the returned message,
        not only in the run's journal. Wrong version caught: the write reply discarded before the message is built."""
        _, out = self._fail(s.declined("DROPPED-REPLY-REASON-2026-10-25", "worktree-agent"))
        self.assertEqual(out["status"], "pause_persist_failed")
        self.assertIn("DROPPED-REPLY-REASON-2026-10-25", out["message"])
        self.assertIn("worktree-agent", out["message"])

    def test_unconfirmed_pause_reachable_from_the_workflow_entry(self):
        # covers: ACD-1300e-3-iv
        # angle: reachability
        """plan-feature.js started through the E2 harness with the write succeeding and the read-back empty returns the
        pause_persist_failed terminal payload carrying the quoted reply."""
        result, out = self._fail(s.shell("WRITE-STDOUT-MARK-3310", 0))
        self.assertEqual((out["status"], out["run_id"], out["gate_id"]), ("pause_persist_failed", RUN, s.GATE))
        self.assertIn("WRITE-STDOUT-MARK-3310", out["message"])
        self.assertEqual([c.agent_type for c in s.of(result, "pause-persist-verify")], [s.EXECUTOR])


if __name__ == "__main__":
    unittest.main()
