"""
MODULE: test_acd_1300e_3_v
GOAL: Behavioural tests for ACD-1300e-3-v -- a declined look-up of a pause record is never reported as nothing to
    resume. Run R resumed with its answer while every look-up attempt (peek-pause-record and read-pause-record, with
    their re-attempts) is declined: the run ends pause_record_unreadable, names the step and the declining agent,
    quotes the reason, says the record is still on disk and was not examined and the resume can be started again with
    the same answer; no author is sent, no answer applied, nothing recorded; record and drafts stay byte-identical.
Red until plan-feature.js classifies a declined look-up apart from an absent or unreadable record.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import _acd_1300e3_support as s  # noqa: E402

AGENT = "worktree-agent"
REASON = "REASON-4471 reading the pause record is not one of my two actions"
LOOKUP_LABELS = [f"{b}{r}" for b in ("peek-pause-record", "read-pause-record") for r in ("", "-retry-1", "-retry-2")]
DECLINED_ALL = {label: s.declined(REASON, AGENT) for label in LOOKUP_LABELS}
RAN_UNREADABLE = {label: s.shell("garbage, not json", 0) for label in LOOKUP_LABELS}
WF_REPLY = "I did not run this read. Reading the pause record is not one of the two actions this agent handles."
PROSE_DECLINED = {label: WF_REPLY for label in LOOKUP_LABELS}


def _resume(ws, over):
    return s.go(ws, s.resume_table(s.pause_record(), **over), s.approve())


class TestDeclinedLookup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws = s.Workspace()
        cls.declined = _resume(cls.ws, DECLINED_ALL)
        cls.ran_unreadable = _resume(cls.ws, RAN_UNREADABLE)

    @classmethod
    def tearDownClass(cls):
        cls.ws.cleanup()

    def test_declined_lookup_is_not_nothing_to_resume_or_not_paused(self):
        # covers: ACD-1300e-3-v
        # angle: criterion
        """Run R resumed with its answer while every peek and read attempt is a decline reply: the terminal status is
        not nothing_to_resume and the run does not continue as though R were not paused."""
        out = s.terminal(self.declined)
        self.assertNotIn(out["status"], ("nothing_to_resume", "unresumable_stale", "paused_awaiting_input"), out)
        self.assertEqual(out["status"], "pause_record_unreadable")
        self.assertEqual([], [c.label for c in self.declined.agent_calls if str(c.label).startswith("stage-")],
                         "the run continued as though R were not paused")

    def test_no_authoring_agent_is_dispatched_for_the_stage(self):
        # covers: ACD-1300e-3-v
        # angle: criterion
        """The dispatch record of the declined resume holds no authoring-agent dispatch for the stage."""
        self.assertTrue(s.store_calls(self.declined), "the look-up must have been attempted")
        self.assertEqual([], [(c.label, c.agent_type) for c in self.declined.agent_calls
                              if str(c.label).endswith("-author") or c.agent_type in ("business-analyst", "product-owner", "it-po")])

    def test_answer_is_not_applied_and_nothing_recorded(self):
        # covers: ACD-1300e-3-v
        # angle: criterion
        """No approval-apply, priority or commit dispatch is made on the declined path, and no clear."""
        self.assertTrue(s.store_calls(self.declined))
        self.assertEqual([], [c.label for c in self.declined.agent_calls
                              if s.AUTHORING.fullmatch(str(c.label)) or str(c.label) == "clear-pause-record"])

    def test_declined_lookup_ends_pause_record_unreadable_with_declined_message(self):
        # covers: ACD-1300e-3-v
        # angle: reachability
        """plan-feature.js started through the E2 harness with args.workspace and resume_answer and all attempts
        declined returns pause_record_unreadable whose message names the step label and the declining agent, quotes the
        reason, says the record is still on disk and was not examined, and says the resume can be started again with
        the same answer."""
        out = s.terminal(self.declined)
        self.assertEqual(out["status"], "pause_record_unreadable")
        low = out["message"].lower()
        self.assertRegex(low, r"(peek|read)-pause-record")
        self.assertIn(AGENT, low)
        self.assertIn("reason-4471", low)
        self.assertIn("declined", low)
        self.assertIn("still on disk", low)
        self.assertIn("not examined", low)
        self.assertIn("same answer", low)

    def test_message_never_says_damaged_malformed_or_absent(self):
        # covers: ACD-1300e-3-v
        # angle: criterion
        """The declined form contains none of the words damaged, malformed or absent, and differs from the form for a
        reply that ran but could not be read."""
        low = s.terminal(self.declined)["message"].lower()
        for word in ("damaged", "malformed", "absent"):
            self.assertNotIn(word, low)
        other = s.terminal(self.ran_unreadable)
        self.assertEqual(other["status"], "pause_record_unreadable")
        self.assertNotEqual(low, other["message"].lower())
        self.assertNotIn("declined", other["message"].lower())

    def test_declined_step_is_not_sent_to_another_agent(self):
        # covers: ACD-1300e-3-v
        # angle: criterion
        """Every look-up attempt (three at most, a distinct label each) is the same command sent to shell-runner; no
        read command is dispatched to any other agent."""
        lookups = [c for c in self.declined.agent_calls if str(c.label).startswith(("peek-pause-record", "read-pause-record"))]
        self.assertTrue(lookups)
        self.assertEqual({c.agent_type for c in lookups}, {s.EXECUTOR})
        labels = [str(c.label) for c in lookups]
        self.assertEqual(len(labels), len(set(labels)), "distinct label per attempt")
        self.assertLessEqual(len(labels), 3, "at most three attempts for the one look-up that was declined")
        self.assertEqual(len({tuple(s.command_lines(c)) for c in lookups}), 1, "same command every attempt")
        others = [c for c in self.declined.agent_calls if "pause_store.py" in str(c.prompt) and c.agent_type != s.EXECUTOR]
        self.assertEqual(others, [])

    def test_record_and_drafts_are_byte_identical_after_a_declined_resume(self):
        # covers: ACD-1300e-3-v
        # angle: real_artifact
        """A record written for real by pause_store.py and eleven drafted AC files in a temporary workspace are hashed
        before and after the declined resume; the hashes are identical."""
        ws = s.Workspace()
        self.addCleanup(ws.cleanup)
        proc = subprocess.run([sys.executable, str(s.PAUSE_STORE_SRC), "--store-dir", str(ws.store), "write", "--run-id", s.RUN_ID,
                               "--record", json.dumps(s.pause_record())], capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        drafts = []
        for n in range(11):
            path = ws.path / "docs" / "acceptance-criteria" / "x" / f"ACD-94{n:02d}.yaml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(f"id: ACD-94{n:02d}\nreadiness: draft\norigin_agent: business-analyst\n".encode("utf-8"))
            drafts.append(path)
        digest = lambda: [hashlib.sha256(p.read_bytes()).hexdigest() for p in [ws.record_file(), *drafts]]  # noqa: E731
        before = digest()
        result = _resume(ws, DECLINED_ALL)
        out = s.terminal(result)
        self.assertEqual(out["status"], "pause_record_unreadable")
        self.assertIn("declined", out["message"].lower(), "the end must be reported as a declined look-up")
        self.assertTrue(s.store_calls(result), "the look-up must have been attempted")
        self.assertEqual(digest(), before)

    def test_second_resume_with_same_answer_applies_it_once_the_step_runs(self):
        # covers: ACD-1300e-3-v
        # angle: seam
        """After the declined resume, starting again with the same answer and a running look-up applies the answer to
        the decision point as ACD-2100c-3 requires."""
        self.assertEqual(s.terminal(self.declined)["status"], "pause_record_unreadable")
        again = s.go(self.ws, s.resume_table(s.pause_record()), s.approve())
        self.assertNotIn((again.result or {}).get("status"), ("pause_record_unreadable", "nothing_to_resume"), again.result)
        labels = s.names(again)
        self.assertIn("commit-stage-output", labels)
        self.assertIn("clear-pause-record", labels)

    def test_declined_lookup_symptom_run_wf_4a8567df_does_not_recur(self):
        # covers: ACD-1300e-3-v
        # angle: discrimination
        """The 2026-10-30 reply (I did not run this read ...) on the look-up leaves the drafts untouched and the author
        unsent. Wrong versions caught: a declined look-up treated as exists false; the declined-reply condition
        dropped from the look-up."""
        result = _resume(self.ws, PROSE_DECLINED)
        out = s.terminal(result)
        self.assertNotIn(out["status"], ("nothing_to_resume", "unresumable_stale"), out)
        self.assertEqual(out["status"], "pause_record_unreadable")
        self.assertIn("declined", out["message"].lower())
        self.assertIn("not one of the two actions", out["message"], "the stated reason is quoted")
        self.assertEqual([], [c.label for c in result.agent_calls if str(c.label).startswith("stage-") and str(c.label).endswith("-author")])
        self.assertNotIn("commit-stage-output", s.names(result))


if __name__ == "__main__":
    unittest.main()
