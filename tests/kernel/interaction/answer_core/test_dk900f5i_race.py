"""
MODULE: tests.kernel.interaction.test_dk900f5i_race
GOAL: Two processes answering one waiting point at the same moment give exactly one ledger entry;
    every later answer is refused naming the first.
BUSINESS CONTEXT: The Atlas server and the terminal command are separate processes.
ARCHITECTURE: Real core, real FileRunStore on a temporary durable root; see core_support.
"""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from kernel.persistence.base import SubmissionRecord
from tests.kernel.helpers import narrow
from tests.kernel.interaction.answer_core import core_support as s


ROUNDS = 20
SIDES = {"terminal": s.STUB, "atlas": s.LIVE}


class CoreCase(unittest.TestCase):
    """A temporary durable root holding one waiting run."""

    run_id = s.RUN

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.store = s.new_store(self.tmp / "logs", self.run_id)

    def race(self, rounds: int) -> list[tuple[str, dict[str, Any]]]:
        """Race `rounds` waiting points (one run each); return (run_id, results by channel)."""
        root, barrier = self.tmp / "race", self.tmp / "barrier"
        barrier.mkdir()
        runs = [f"{s.RUN}-{n}" for n in range(rounds)]
        for run_id in runs:
            s.new_store(root, run_id)
        procs = {}
        for channel, choice in SIDES.items():
            turns = [{"run_id": r, "raw": s.answer(choice, run_id=r)} for r in runs]
            procs[channel] = s.spawn_child(self.tmp, {
                "root": str(root), "rounds": turns, "waiting": s.point(), "channel": channel,
                "label": channel, "barrier": str(barrier), "widen": True})
        for child in procs.values():
            self.addCleanup(child.kill_if_running)
        out = {channel: s.finish_child(proc) for channel, proc in procs.items()}
        self.race_root = root
        return [(run_id, {c: out[c][n] for c in SIDES}) for n, run_id in enumerate(runs)]

    def winner_of(self, results: dict[str, Any]) -> tuple[str, str]:
        """Return (winner channel, loser channel), asserting exactly one was accepted."""
        accepted = [c for c, r in results.items() if r["accepted"]]
        self.assertEqual(len(accepted), 1, results)
        return accepted[0], next(c for c in SIDES if c != accepted[0])

    def assert_names(self, refusal: dict[str, Any], entry: SubmissionRecord) -> None:
        """Assert an already-answered refusal that names the recorded entry."""
        self.assertEqual((refusal["accepted"], refusal["code"]), (False, "not_pending"), refusal)
        details = refusal["details"]
        self.assertEqual(details["reason"], "conflicting_duplicate")
        self.assertEqual(details["interaction_id"], s.QUESTION)
        self.assertEqual(details["recorded_answer"], entry.submission.response)
        self.assertEqual(details["channel"], entry.channel)
        self.assertEqual(datetime.fromisoformat(details["recorded_at"]), entry.accepted_at)


class TestTwoProcessRace(CoreCase):
    """Real processes, a widened check-to-write window."""

    def test_two_processes_racing_one_waiting_point_write_exactly_one_entry(self) -> None:
        # covers: DK-900f-5-i
        # angle: discrimination
        for run_id, results in self.race(ROUNDS):
            with self.subTest(run_id=run_id):
                won, _ = self.winner_of(results)
                store = s.FileRunStore(self.race_root)
                self.assertEqual(s.ledger_files(store, run_id), [f"{s.QUESTION}.json"])
                entry = narrow(store.get_submission(run_id, s.QUESTION))
                self.assertEqual((entry.channel, entry.submission.response),
                                 (won, {"choice_id": SIDES[won]}))

    def test_loser_is_refused_as_already_answered_naming_answer_channel_and_time(self) -> None:
        # covers: DK-900f-5-i
        # angle: criterion
        (run_id, results), = self.race(1)
        _, lost = self.winner_of(results)
        entry = narrow(s.FileRunStore(self.race_root).get_submission(run_id, s.QUESTION))
        self.assert_names(results[lost], entry)

    def test_refused_submission_leaves_the_entry_file_unchanged(self) -> None:
        # covers: DK-900f-5-i
        # angle: real_artifact
        self.assertTrue(s.submit(self.store, s.answer()).accepted)
        path = self.store.run_dir(s.RUN) / "submissions" / f"{s.QUESTION}.json"
        before = (path.read_bytes(), path.stat().st_mtime_ns)
        refused = s.submit(self.store, s.answer(s.LIVE), channel="atlas")
        self.assertFalse(refused.accepted)
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), before)

    def test_run_continues_once_with_the_recorded_answer_only(self) -> None:
        # covers: DK-900f-5-i
        # angle: criterion
        (run_id, results), = self.race(1)
        won, lost = self.winner_of(results)
        self.assertEqual(results[lost]["resumed"], [])
        self.assertEqual(len(results[won]["resumed"]), 1)
        entry = narrow(s.FileRunStore(self.race_root).get_submission(run_id, s.QUESTION))
        self.assertEqual(results[won]["resumed"][0], entry.submission.model_dump(mode="json"))

    def test_third_answer_from_new_process_is_refused_naming_the_first_answer(self) -> None:
        # covers: DK-900f-5-i
        # angle: criterion
        first = s.submit(self.store, s.answer(), clock=lambda: s.ANSWERED_AT)
        self.assertTrue(first.accepted, first.message)
        entry = narrow(self.store.get_submission(s.RUN, s.QUESTION))
        later = (s.ANSWERED_AT + timedelta(minutes=1)).isoformat()
        third = s.submit_in_child(self.tmp, s.job(self.tmp / "logs", s.answer(s.LIVE), "atlas",
                                                  clock=later))
        self.assert_names(third, entry)
        self.assertEqual(datetime.fromisoformat(third["details"]["recorded_at"]), s.ANSWERED_AT)
        self.assertEqual(third["resumed"], [])

    def test_race_children_reach_the_core_through_its_public_submit_entry(self) -> None:
        # covers: DK-900f-5-i
        # angle: reachability
        (run_id, results), = self.race(1)
        won, lost = self.winner_of(results)
        self.assertEqual(results[lost]["code"], "not_pending")
        self.assertEqual(
            s.ledger_files(s.FileRunStore(self.race_root), run_id), [f"{s.QUESTION}.json"])


if __name__ == "__main__":
    unittest.main()
