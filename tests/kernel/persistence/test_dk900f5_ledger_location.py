"""
MODULE: tests.kernel.persistence.test_dk900f5_ledger_location
GOAL: Prove the core's ledger entry is a file of the run's own directory under the durable log
    root that a new process, started from another workspace, reads unchanged.
BUSINESS CONTEXT: A run outlives the process and workspace that recorded its answer (ADR-084 5).
ARCHITECTURE: The core writes through the real FileRunStore; a fresh subprocess with another
    working directory reads the entry back with a new store.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from tests.kernel.interaction.answer_core import core_support as s

READER = (
    "import json, sys\n"
    "from pathlib import Path\n"
    "from kernel.persistence.run_store import FileRunStore\n"
    "e = FileRunStore(Path(sys.argv[1])).get_submission(sys.argv[2], sys.argv[3])\n"
    "print(json.dumps(e.model_dump(mode='json')))\n")


class TestLedgerLivesWithTheRun(unittest.TestCase):
    """One file under <root>/runs/<run-id>/submissions/."""

    def test_ledger_entry_lives_in_run_directory_and_a_new_process_reads_it(self) -> None:
        # covers: DK-900f-5
        # angle: real_artifact
        with tempfile.TemporaryDirectory() as tmp:
            root, elsewhere = Path(tmp) / "logs", Path(tmp) / "other-workspace"
            elsewhere.mkdir()
            store = s.new_store(root)
            result = s.submit(store, s.answer(), clock=lambda: s.ANSWERED_AT)
            self.assertTrue(result.accepted, result.message)
            path = root / "runs" / s.RUN / "submissions" / f"{s.QUESTION}.json"
            written = json.loads(path.read_text(encoding="utf-8"))
            done = subprocess.run(
                [sys.executable, "-c", READER, str(root), s.RUN, s.QUESTION], cwd=elsewhere,
                env=s.child_env(), capture_output=True, text=True, timeout=s.TIMEOUT, check=False)
            self.assertEqual(done.returncode, 0, done.stderr[-2000:])
            read = json.loads(done.stdout)
            self.assertEqual(read, written)
            self.assertEqual(read["submission"]["response"], {"choice_id": s.STUB})
            self.assertEqual(read["channel"], "terminal")
            self.assertEqual(read["answerer"]["kind"], "human")
            self.assertEqual(datetime.fromisoformat(read["accepted_at"]), s.ANSWERED_AT)


if __name__ == "__main__":
    unittest.main()
