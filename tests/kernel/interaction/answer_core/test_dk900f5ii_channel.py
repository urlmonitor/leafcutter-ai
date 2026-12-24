"""
MODULE: tests.kernel.interaction.test_dk900f5ii_channel
GOAL: A person's answer with no verified person channel is refused as channel_unverified before the
    full answer parse, whatever the submitter wrote about themselves.
BUSINESS CONTEXT: Submitter-written fields are no evidence of a person (ADR-085 3.1, 3.2).
ARCHITECTURE: Real core, real FileRunStore on a temporary durable root; see core_support.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from kernel.interaction.core import AnswerResult
from tests.kernel.helpers import narrow
from tests.kernel.interaction.answer_core import core_support as s


class CoreCase(unittest.TestCase):
    """A temporary durable root holding one waiting run."""

    run_id = s.RUN

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.store = s.new_store(self.tmp / "logs", self.run_id)

    def assert_unverified(self, result: AnswerResult) -> None:
        """Assert the provenance refusal."""
        self.assertFalse(result.accepted)
        self.assertEqual(result.code, "channel_unverified", result.message)


class TestChannelVerdict(CoreCase):
    """Only the entry point's channel parameter counts."""

    def test_host_node_channel_answer_is_refused_as_channel_unverified(self) -> None:
        # covers: DK-900f-5-ii
        # angle: discrimination
        raw = s.answer(relayed_by="host-node-7", channel="terminal")
        self.assert_unverified(s.submit(self.store, raw, channel="host_node"))

    def test_submitter_fields_never_change_the_channel_verdict(self) -> None:
        # covers: DK-900f-5-ii
        # angle: criterion
        claims = [{}, {"relayed_by": "terminal"}, {"channel": "terminal"}, {"channel": "atlas"},
                  {"relayed_by": "atlas", "channel": "atlas"}]
        for channel in ("host_node", "session"):
            for claim in claims:
                with self.subTest(channel=channel, claim=claim):
                    self.assert_unverified(s.submit(self.store, {**s.answer(), **claim}, channel=channel))
        # A non-human actor keeps its existing earlier code and is never accepted either.
        for channel in ("host_node", "terminal"):
            with self.subTest(channel=channel, actor="host"):
                refused = s.submit(self.store, s.answer(actor_kind="host"), channel=channel)
                self.assertEqual((refused.accepted, refused.code), (False, "actor_mismatch"))
        # A verified channel stays verified whatever the submitter claims about relaying.
        accepted = s.submit(self.store, s.answer(relayed_by="claude-session"), channel="atlas")
        self.assertTrue(accepted.accepted, accepted.message)

    def test_channel_refusal_writes_no_ledger_entry_and_run_keeps_waiting(self) -> None:
        # covers: DK-900f-5-ii
        # angle: criterion
        before = s.run_files(self.store)
        resumed: list[dict] = []
        result = s.submit(self.store, s.answer(channel="terminal"), channel="host_node",
                          resume=resumed.append)
        self.assert_unverified(result)
        self.assertEqual(resumed, [])
        self.assertIsNone(self.store.get_submission(s.RUN, s.QUESTION))
        self.assertEqual(s.run_files(self.store), before)

    def test_malformed_answer_from_unverified_channel_gets_the_provenance_reason(self) -> None:
        # covers: DK-900f-5-ii
        # angle: criterion
        raw = s.answer(response={"free_text": ""})
        self.assert_unverified(s.submit(self.store, raw, channel="host_node"))
        # Control: the same answer is malformed, which a verified channel is told.
        control = s.submit(self.store, raw, channel="terminal")
        self.assertEqual((control.accepted, control.code), (False, "schema_invalid"))

    def test_same_answer_through_verified_terminal_is_accepted_afterwards(self) -> None:
        # covers: DK-900f-5-ii
        # angle: criterion
        self.assert_unverified(s.submit(self.store, s.answer(), channel="host_node"))
        result = s.submit(self.store, s.answer(), channel="terminal")
        self.assertTrue(result.accepted, result.message)
        self.assertFalse(result.replayed)
        self.assertEqual(s.ledger_files(self.store), [f"{s.QUESTION}.json"])
        entry = narrow(self.store.get_submission(s.RUN, s.QUESTION))
        self.assertEqual(entry.channel, "terminal")

    def test_core_refusal_reachable_from_a_fresh_process(self) -> None:
        # covers: DK-900f-5-ii
        # angle: reachability
        result = s.submit_in_child(
            self.tmp, s.job(self.tmp / "logs", s.answer(channel="terminal"), "host_node"))
        self.assertEqual((result["accepted"], result["code"]), (False, "channel_unverified"), result)
        self.assertEqual(result["resumed"], [])
        self.assertEqual(s.ledger_files(self.store), [])


if __name__ == "__main__":
    unittest.main()
