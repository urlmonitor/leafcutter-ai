"""
MODULE: tests.kernel.interaction.test_dk900f5iv_choices
GOAL: An answer naming a choice the gate does not offer is refused listing the offered choices and
    takes no ledger slot.
BUSINESS CONTEXT: A refused answer must not lock the person out of the waiting point.
ARCHITECTURE: Real core, real FileRunStore on a temporary durable root; see core_support.
"""

from __future__ import annotations

import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path

from kernel.interaction.core import AnswerResult
from tests.kernel.helpers import narrow
from tests.kernel.interaction.answer_core import core_support as s


BA = s.point("question-ba-0411", "business-analyst", s.PLAN_CHOICES)


class CoreCase(unittest.TestCase):
    """A temporary durable root holding one waiting run."""

    run_id = s.PLAN_RUN

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.store = s.new_store(self.tmp / "logs", self.run_id)

    def send(self, choice: str,
             resume: Callable[[dict], object] | None = None) -> AnswerResult:
        """Submit `choice` at the business-analyst gate through atlas."""
        raw = s.answer(choice, run_id=s.PLAN_RUN, interaction_id="question-ba-0411")
        return s.submit(self.store, raw, BA, "atlas", run_id=s.PLAN_RUN, resume=resume)


class TestOfferedChoicesOnly(CoreCase):
    """The gate offers approve, edit and cancel."""

    def test_choice_not_offered_is_refused_listing_offered_choices_in_order(self) -> None:
        # covers: DK-900f-5-iv
        # angle: discrimination
        result = self.send("approve all")
        self.assertFalse(result.accepted)
        self.assertEqual(result.code, "semantic_invalid", result.message)
        self.assertEqual(result.details["offered_choices"], ["approve", "edit", "cancel"])

    def test_unfitting_answer_writes_no_entry_and_run_keeps_waiting(self) -> None:
        # covers: DK-900f-5-iv
        # angle: criterion
        before = s.run_files(self.store, s.PLAN_RUN)
        resumed: list[dict] = []
        self.assertFalse(self.send("approve all", resume=resumed.append).accepted)
        self.assertEqual(resumed, [])
        self.assertEqual(s.ledger_files(self.store, s.PLAN_RUN), [])
        self.assertEqual(s.run_files(self.store, s.PLAN_RUN), before)

    def test_next_valid_answer_is_accepted_as_first_for_the_gate(self) -> None:
        # covers: DK-900f-5-iv
        # angle: criterion
        self.assertFalse(self.send("approve all").accepted)
        result = self.send("approve")
        self.assertTrue(result.accepted, result.message)
        self.assertFalse(result.replayed)
        entry = narrow(self.store.get_submission(s.PLAN_RUN, "question-ba-0411"))
        self.assertEqual((entry.channel, entry.submission.response), ("atlas", {"choice_id": "approve"}))

    def test_choice_refusal_reachable_from_a_fresh_process(self) -> None:
        # covers: DK-900f-5-iv
        # angle: reachability
        raw = s.answer("approve all", run_id=s.PLAN_RUN, interaction_id="question-ba-0411")
        result = s.submit_in_child(self.tmp, s.job(
            self.tmp / "logs", raw, "atlas", spec=BA, run_id=s.PLAN_RUN))
        self.assertEqual((result["accepted"], result["code"]), (False, "semantic_invalid"), result)
        self.assertEqual(result["details"]["offered_choices"], ["approve", "edit", "cancel"])


if __name__ == "__main__":
    unittest.main()
