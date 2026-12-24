"""
MODULE: tests.kernel.interaction.test_dk900f5iii_gate
GOAL: An answer for a gate the run is not waiting at is refused naming the gate it waits at, and the
    run keeps waiting.
BUSINESS CONTEXT: Accepting it would apply a person's decision to the wrong stage.
ARCHITECTURE: Real core, real FileRunStore on a temporary durable root; see core_support.
"""

from __future__ import annotations

import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path

from kernel.interaction.core import AnswerResult
from tests.kernel.interaction.answer_core import core_support as s


PO = s.point("question-po-0411", "product-owner", s.PLAN_CHOICES)
BA = s.point("question-ba-0411", "business-analyst", s.PLAN_CHOICES)
KNOWN = ("question-po-0411", "question-ba-0411", "it-po")


class CoreCase(unittest.TestCase):
    """A temporary durable root holding one waiting run."""

    run_id = s.PLAN_RUN

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.store = s.new_store(self.tmp / "logs", self.run_id)
        self.assertTrue(self.send("question-po-0411", PO).accepted)
        drafts = self.store.run_dir(s.PLAN_RUN) / "drafts"
        drafts.mkdir()
        (drafts / "DK-999.yaml").write_text("id: DK-999\n", encoding="utf-8", newline="\n")

    def send(self, interaction_id: str, waiting: dict = BA,
             resume: Callable[[dict], object] | None = None) -> AnswerResult:
        """Submit "approve" for `interaction_id` while the run waits at `waiting`."""
        raw = s.answer("approve", run_id=s.PLAN_RUN, interaction_id=interaction_id)
        return s.submit(self.store, raw, waiting, "terminal", run_id=s.PLAN_RUN,
                        known_ids=KNOWN, resume=resume)

    def assert_refused_at_ba(self, result: AnswerResult, reason: str) -> None:
        """Assert a not_pending refusal naming the business-analyst gate."""
        self.assertFalse(result.accepted)
        self.assertEqual(result.code, "not_pending", result.message)
        self.assertEqual(result.details["reason"], reason)
        self.assertEqual(result.details["waiting_gate_id"], "business-analyst")


class TestOnlyTheCurrentGate(CoreCase):
    """product-owner is answered, the run waits at business-analyst."""

    def test_answer_for_other_or_answered_gate_is_refused_naming_current_gate(self) -> None:
        # covers: DK-900f-5-iii
        # angle: discrimination
        self.assert_refused_at_ba(self.send("it-po"), "not_waiting_here")
        # A byte-identical resend would be a replay, so the late "approve" carries a later revision.
        raw = s.answer("approve", run_id=s.PLAN_RUN, interaction_id="question-po-0411",
                       expected_state_revision=1)
        late = s.submit(self.store, raw, BA, "terminal", run_id=s.PLAN_RUN, known_ids=KNOWN)
        self.assert_refused_at_ba(late, "conflicting_duplicate")

    def test_refused_gate_submissions_write_nothing_and_leave_product_owner_answer(self) -> None:
        # covers: DK-900f-5-iii
        # angle: criterion
        path = self.store.run_dir(s.PLAN_RUN) / "submissions" / "question-po-0411.json"
        before = path.read_bytes()
        self.assertFalse(self.send("it-po").accepted)
        raw = s.answer("approve", run_id=s.PLAN_RUN, interaction_id="question-po-0411",
                       expected_state_revision=1)
        self.assertFalse(s.submit(self.store, raw, BA, "terminal", run_id=s.PLAN_RUN,
                                  known_ids=KNOWN).accepted)
        self.assertEqual(s.ledger_files(self.store, s.PLAN_RUN), ["question-po-0411.json"])
        self.assertEqual(path.read_bytes(), before)

    def test_run_stays_waiting_at_business_analyst_with_drafts_unchanged(self) -> None:
        # covers: DK-900f-5-iii
        # angle: criterion
        before = s.run_files(self.store, s.PLAN_RUN)
        resumed: list[dict] = []
        self.assertFalse(self.send("it-po", resume=resumed.append).accepted)
        raw = s.answer("approve", run_id=s.PLAN_RUN, interaction_id="question-po-0411",
                       expected_state_revision=1)
        self.assertFalse(s.submit(self.store, raw, BA, "terminal", run_id=s.PLAN_RUN,
                                  known_ids=KNOWN, resume=resumed.append).accepted)
        self.assertEqual(resumed, [])
        self.assertIn("drafts/DK-999.yaml", before)
        self.assertEqual(s.run_files(self.store, s.PLAN_RUN), before)

    def test_correctly_addressed_answer_is_accepted_after_the_refusals(self) -> None:
        # covers: DK-900f-5-iii
        # angle: criterion
        self.assertFalse(self.send("it-po").accepted)
        result = self.send("question-ba-0411")
        self.assertTrue(result.accepted, result.message)
        self.assertFalse(result.replayed)
        self.assertEqual(s.ledger_files(self.store, s.PLAN_RUN),
                         ["question-ba-0411.json", "question-po-0411.json"])

    def test_gate_refusal_reachable_from_a_fresh_process(self) -> None:
        # covers: DK-900f-5-iii
        # angle: reachability
        raw = s.answer("approve", run_id=s.PLAN_RUN, interaction_id="it-po")
        result = s.submit_in_child(self.tmp, s.job(
            self.tmp / "logs", raw, "terminal", spec=BA, run_id=s.PLAN_RUN, known_ids=list(KNOWN)))
        self.assertEqual((result["accepted"], result["code"]), (False, "not_pending"), result)
        self.assertEqual(result["details"]["waiting_gate_id"], "business-analyst")


if __name__ == "__main__":
    unittest.main()
