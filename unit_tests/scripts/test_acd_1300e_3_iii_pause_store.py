"""
MODULE: test_acd_1300e_3_iii_pause_store
GOAL: CLI tests for ACD-1300e-3-iii on scripts/pause_store.py -- `write` accepts the record as one percent-encoded
    argument (`--record-encoded`), decodes it strictly (an invalid escape or invalid UTF-8 is a non-zero exit with a
    stderr line naming the decode failure and no stored file), and stores exactly the decoded JSON object; the
    existing `--record` raw-JSON input keeps working.
Red until pause_store.py gains `--record-encoded`.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote

PAUSE_STORE = Path(__file__).resolve().parents[2] / "scripts" / "pause_store.py"
RECORD = {
    "run_id": "r-enc", "gate_id": "gate-ba", "status": "paused_awaiting_input",
    "context": {"rule_check": "Unexpected token 'X'", "request": "keep $HOME and `pwd` literal \\ done\nGröße: 5 – ok"},
}


def _cli(store: Path, *argv: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(PAUSE_STORE), "--store-dir", str(store), *argv],
                          capture_output=True, timeout=30)


class TestPauseStoreEncodedRecord(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="acd1300e3iii-")
        self.addCleanup(self._tmp.cleanup)
        self.store = Path(self._tmp.name) / "paused_runs"

    def test_invalid_encoded_record_exits_non_zero_and_stores_nothing(self):
        # covers: ACD-1300e-3-iii
        # angle: failure
        """write with an encoded record holding an invalid escape or invalid UTF-8 exits non-zero with a stderr line
        naming the decode failure and stores no file; the existing --record raw-JSON input still works."""
        for label, bad in (("invalid escape", "%7Bbad%ZZ"), ("invalid utf-8", "%FF%FE%7B%7D")):
            proc = _cli(self.store, "write", "--run-id", "r-bad", "--record-encoded", bad)
            err = proc.stderr.decode("utf-8", "replace").lower()
            self.assertNotEqual(proc.returncode, 0, label)
            self.assertIn("decod", err, f"{label}: stderr must name the decode failure, got {err!r}")
            self.assertNotIn("unrecognized arguments", err, f"{label}: the flag must exist")
            self.assertFalse(self.store.exists() and list(self.store.glob("*.json")), f"{label}: nothing may be stored")
        raw = _cli(self.store, "write", "--run-id", "r-raw", "--record", json.dumps(RECORD))
        self.assertEqual(raw.returncode, 0, raw.stderr.decode("utf-8", "replace"))
        self.assertTrue((self.store / "r-raw.json").is_file())

    def test_pause_store_cli_encoded_record_is_reachable_as_a_subprocess(self):
        # covers: ACD-1300e-3-iii
        # angle: reachability
        """pause_store.py run as a subprocess (--store-dir <tmp> write ... with the encoded record argument) writes a
        file that decodes to exactly the encoded JSON object, and `read` prints it ASCII-safe."""
        encoded = quote(json.dumps(RECORD), safe="").replace("~", "%7E")
        proc = _cli(self.store, "write", "--run-id", "r-enc", "--record-encoded", encoded)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        stored = json.loads((self.store / "r-enc.json").read_text(encoding="utf-8"))
        self.assertEqual({k: v for k, v in stored.items() if k != "created_at"}, RECORD)
        read = _cli(self.store, "read", "--run-id", "r-enc")
        self.assertEqual(read.returncode, 0)
        shown = json.loads(read.stdout.decode("ascii"))
        self.assertTrue(shown["exists"])
        self.assertEqual(shown["record"]["context"], RECORD["context"])


if __name__ == "__main__":
    unittest.main()
