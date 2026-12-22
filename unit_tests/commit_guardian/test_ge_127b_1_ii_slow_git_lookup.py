"""
MODULE: unit_tests/commit_guardian/test_ge_127b_1_ii_slow_git_lookup.py
COVERS: GE-127b-1-ii -- a git lookup that is only slow does not count as git
    being unreachable.

GOAL: The per-call subprocess budget the ratchet gives git must be at least
    120 seconds (the fixed 15 s timed out a large Windows merge), and a call
    that still exceeds the budget keeps ending in the could-not-be-read
    PreviousLengthSourceError of GE-127b-1-i.
"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

_GUARDIAN_DIR = Path(__file__).resolve().parents[2] / "templates" / "scripts" / "commit_guardian"
sys.path.insert(0, str(_GUARDIAN_DIR))
import _file_size_ratchet as ratchet  # noqa: E402

_MIN_BUDGET_SECONDS = 120


class TestSlowGitLookup(unittest.TestCase):
    # covers: GE-127b-1-ii

    def test_ge_127b_1_ii_a_git_lookup_slower_than_15s_inside_the_budget_is_used(self):
        # covers: GE-127b-1-ii
        # angle: boundary
        """_run_git and _read_blob_bytes pass a per-call timeout >= 120s."""
        ok = subprocess.CompletedProcess(["git"], 0, stdout="", stderr="")
        with mock.patch.object(ratchet.subprocess, "run", return_value=ok) as run:
            ratchet._run_git(["cat-file", "-e", "HEAD:x.py"])
        self.assertEqual(run.call_count, 1)
        self.assertGreaterEqual(run.call_args.kwargs["timeout"], _MIN_BUDGET_SECONDS)

        blob = subprocess.CompletedProcess(["git"], 0, stdout=b"a\n", stderr=b"")
        with mock.patch.object(ratchet.subprocess, "run", return_value=blob) as run:
            ratchet._read_blob_bytes("x.py", "HEAD")
        self.assertEqual(run.call_count, 1)
        self.assertGreaterEqual(run.call_args.kwargs["timeout"], _MIN_BUDGET_SECONDS)

    def test_ge_127b_1_ii_a_git_call_past_the_budget_still_refuses_as_could_not_be_read(self):
        # covers: GE-127b-1-ii
        # angle: failure
        """TimeoutExpired still raises PreviousLengthSourceError (unchanged)."""
        expired = subprocess.TimeoutExpired(cmd="git", timeout=_MIN_BUDGET_SECONDS)
        with mock.patch.object(ratchet.subprocess, "run", side_effect=expired):
            with self.assertRaises(ratchet.PreviousLengthSourceError) as ctx:
                ratchet._run_git(["cat-file", "-e", "HEAD:x.py"])
        self.assertIn("the previous lengths could not be read", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
