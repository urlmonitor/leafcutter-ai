"""
MODULE: tests.kernel.interaction.test_dk900f5v_restart
GOAL: An answer recorded just before the process stops is kept and a later answer is refused naming
    it. (The runtime resume entries of the design need kernel/graphs/runtime.py, DK-900b-1.)
BUSINESS CONTEXT: The ledger entry is the commit point for an answer.
ARCHITECTURE: Real core, real FileRunStore on a temporary durable root; see core_support.
"""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from tests.kernel.interaction.answer_core import core_support as s
from tests.kernel.interaction.answer_core.core_race_child import CRASH_CODE


class CoreCase(unittest.TestCase):
    """A temporary durable root holding one waiting run."""

    run_id = s.RUN

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.store = s.new_store(self.tmp / "logs", self.run_id)

    def answer_and_die(self) -> None:
        """Answer in a child killed after the ledger write, before the run continues."""
        task = s.job(self.tmp / "logs", s.answer(), "terminal",
                     clock=s.ANSWERED_AT.isoformat(), crash_on_resume=True)
        s.finish_child(s.spawn_child(self.tmp, task), expect=CRASH_CODE)


class TestAnswerSurvivesTheProcess(CoreCase):
    """The process dies between the ledger write and the continue."""

    def test_new_process_finds_the_ledger_entry_with_same_answer_channel_and_time(self) -> None:
        # covers: DK-900f-5-v
        # angle: real_artifact
        self.answer_and_die()
        entry = s.FileRunStore(self.tmp / "logs").get_submission(s.RUN, s.QUESTION)
        self.assertIsNotNone(entry, "the answer was lost with the process")
        assert entry is not None
        self.assertEqual(entry.submission.response, {"choice_id": s.STUB})
        self.assertEqual(entry.channel, "terminal")
        self.assertEqual(entry.accepted_at, s.ANSWERED_AT)

    def test_answer_after_restart_is_refused_naming_the_first_answer_time(self) -> None:
        # covers: DK-900f-5-v
        # angle: criterion
        self.answer_and_die()
        late = s.submit_in_child(self.tmp, s.job(
            self.tmp / "logs", s.answer(s.LIVE), "atlas",
            clock=(s.ANSWERED_AT + timedelta(minutes=5)).isoformat()))
        self.assertEqual((late["accepted"], late["code"]), (False, "not_pending"), late)
        self.assertEqual(late["details"]["reason"], "conflicting_duplicate")
        self.assertEqual(datetime.fromisoformat(late["details"]["recorded_at"]), s.ANSWERED_AT)
        self.assertEqual(late["resumed"], [])


if __name__ == "__main__":
    unittest.main()
